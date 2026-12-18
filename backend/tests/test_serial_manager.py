"""Serial manager: concurrency, identification, duplicates, disconnection."""

from __future__ import annotations

import pytest

from app.services.observations import LinkState, ObservationKind
from app.services.serial_manager import PortSelection, SerialManager, classify_serial_error
from tests.conftest import NOT_DETECTED, FakeSerial, ListSink, detection_block, wait_until


def make_manager(fakes: dict[str, FakeSerial | Exception], **kw) -> SerialManager:
    def factory(port: str, baud: int):
        f = fakes[port]
        if isinstance(f, Exception):
            raise f
        return f

    return SerialManager(serial_factory=factory, identify_on_connect=False, **kw)


def test_reads_two_ports_concurrently_and_identifies_stations():
    fakes = {"COM5": FakeSerial([detection_block("Station_B", -61)]), "COM6": FakeSerial([detection_block("Station_A", -64)])}
    m, sink = make_manager(fakes), ListSink()
    m.start(sink)
    try:
        m.select([PortSelection("COM5"), PortSelection("COM6")])
        assert wait_until(lambda: len(sink.of_kind(ObservationKind.DETECTION)) == 2)
        dets = {o.station_id: o for o in sink.of_kind(ObservationKind.DETECTION)}
        assert dets["Station_A"].rssi == -64 and dets["Station_A"].port == "COM6"
        assert dets["Station_B"].rssi == -61 and dets["Station_B"].port == "COM5"
        links = m.link_statuses()
        assert links["Station_A"].state == LinkState.ONLINE and links["Station_B"].state == LinkState.ONLINE
    finally:
        m.stop()


def test_identification_from_boot_banner_without_detection():
    fakes = {"COM7": FakeSerial([b"ets Jul 29 2019\r\nAMAN - Station B Starting\r\n" + NOT_DETECTED])}
    m, sink = make_manager(fakes), ListSink()
    m.start(sink)
    try:
        m.select([PortSelection("COM7")])
        assert wait_until(lambda: m.worker("COM7").identified_station == "Station_B")
        assert wait_until(lambda: sink.of_kind(ObservationKind.NOT_DETECTED))
        assert sink.of_kind(ObservationKind.NOT_DETECTED)[0].station_id == "Station_B"
    finally:
        m.stop()


def test_duplicate_station_assignment_is_prevented():
    fakes = {
        "COM5": FakeSerial([detection_block("Station_A", -60)], repeat=None),
        "COM6": FakeSerial([b"", b"", detection_block("Station_A", -80), detection_block("Station_A", -81)]),
    }
    m, sink = make_manager(fakes), ListSink()
    m.start(sink)
    try:
        m.select([PortSelection("COM5")])
        assert wait_until(lambda: m.worker("COM5").identified_station == "Station_A")
        m.select([PortSelection("COM5"), PortSelection("COM6")])
        assert wait_until(lambda: m.worker("COM6").conflict is not None)
        assert "both report Station_A" in m.worker("COM6").conflict
        # Data from the conflicting port is ignored.
        assert all(o.port == "COM5" for o in sink.of_kind(ObservationKind.DETECTION))
        assert m.link_statuses()["Station_A"].port == "COM5"
    finally:
        m.stop()


def test_selection_validation():
    with pytest.raises(ValueError):
        SerialManager.validate_selection([PortSelection("COM5"), PortSelection("COM5")])
    with pytest.raises(ValueError):
        SerialManager.validate_selection([PortSelection("COM5", "Station_A"), PortSelection("COM6", "Station_A")])
    SerialManager.validate_selection([PortSelection("COM5", "Station_A"), PortSelection("COM6", "Station_B")])


def test_expected_station_used_until_firmware_identifies():
    fakes = {"COM8": FakeSerial([NOT_DETECTED])}
    m, sink = make_manager(fakes), ListSink()
    m.start(sink)
    try:
        m.select([PortSelection("COM8", "Station_B")])
        assert wait_until(lambda: sink.of_kind(ObservationKind.NOT_DETECTED))
        assert sink.of_kind(ObservationKind.NOT_DETECTED)[0].station_id == "Station_B"
    finally:
        m.stop()


def test_port_in_use_is_retried_with_readable_error():
    err = PermissionError(13, "Access is denied.")
    m = make_manager({"COM5": err})
    m.start(ListSink())
    try:
        m.select([PortSelection("COM5", "Station_A")])
        w = m.worker("COM5")
        assert wait_until(lambda: w.state.value == "retrying")
        assert "already in use" in w.message
        assert "Serial Monitor" in w.hint
        assert m.link_statuses()["Station_A"].state == LinkState.ERROR
    finally:
        m.stop()


def test_disconnect_is_detected_and_station_goes_offline():
    fake = FakeSerial([detection_block("Station_A", -55)])
    m, sink = make_manager({"COM6": fake}), ListSink()
    m.start(sink)
    try:
        m.select([PortSelection("COM6")])
        assert wait_until(lambda: m.link_statuses().get("Station_A") and m.link_statuses()["Station_A"].operational)
        fake.unplugged = True
        assert wait_until(lambda: not m.link_statuses()["Station_A"].operational)
        assert "disconnected" in (m.worker("COM6").message or "")
    finally:
        m.stop()


def test_silent_port_is_not_operational():
    clock = {"t": 1000.0}
    fake = FakeSerial([detection_block("Station_A", -55)])
    m, sink = make_manager({"COM6": fake}, silence_timeout_s=8.0), ListSink()
    m.clock = lambda: clock["t"]
    m.start(sink)
    try:
        m.select([PortSelection("COM6")])
        m.worker("COM6").clock = lambda: clock["t"]
        assert wait_until(lambda: m.worker("COM6").identified_station == "Station_A")
        assert m.link_statuses()["Station_A"].state == LinkState.ONLINE
        clock["t"] += 20
        assert m.link_statuses()["Station_A"].state == LinkState.SILENT
    finally:
        m.stop()


def test_stop_releases_ports():
    fake = FakeSerial([NOT_DETECTED])
    m = make_manager({"COM6": fake})
    m.start(ListSink())
    m.select([PortSelection("COM6", "Station_A")])
    assert wait_until(lambda: m.worker("COM6").is_connected)
    m.stop()
    assert fake.closed


def test_identify_on_connect_pulses_reset():
    fake = FakeSerial([b"AMAN - Station A Starting\r\n"])
    m = SerialManager(serial_factory=lambda p, b: fake, identify_on_connect=True)
    m.start(ListSink())
    try:
        m.select([PortSelection("COM6")])
        assert wait_until(lambda: fake.reset_pulses >= 1)
    finally:
        m.stop()


@pytest.mark.parametrize(
    "exc,needle",
    [
        (PermissionError(13, "Access is denied."), "already in use"),
        (FileNotFoundError(2, "The system cannot find the file specified."), "not found"),
        (OSError("ClearCommError failed"), "disconnected"),
    ],
)
def test_error_classification(exc, needle):
    msg, hint = classify_serial_error(exc, "COM5")
    assert needle in msg and hint


def test_repeated_blocks_in_one_scan_give_one_sample():
    """Active scanning can print the same device twice per scan (adv + scan response)."""
    block = detection_block("Station_A", -50)
    second = block.replace(b"Scanning for child...\r\n", b"").replace(b"-50", b"-52")
    fakes = {"COM6": FakeSerial([block + second + detection_block("Station_A", -55)])}
    m, sink = make_manager(fakes), ListSink()
    m.start(sink)
    try:
        m.select([PortSelection("COM6")])
        assert wait_until(lambda: m.worker("COM6").counters["scans"] == 2)
        assert wait_until(lambda: len(sink.of_kind(ObservationKind.DETECTION)) == 2)
        assert [o.rssi for o in sink.of_kind(ObservationKind.DETECTION)] == [-50, -55]
        assert m.worker("COM6").counters["duplicates"] == 1
        assert m.worker("COM6").counters["detections"] == 3  # all valid blocks are still counted and logged
    finally:
        m.stop()
