"""Serial parsing against the exact output format of the AMAN station firmware."""

from __future__ import annotations

from collections import Counter

import pytest

from app.services.serial_parser import ParsedKind, SerialLineParser, normalize_station_id, validate_rssi
from tests.conftest import NOT_DETECTED, detection_block


def kinds(events):
    return [e.kind for e in events]


def test_parses_station_a_detection():
    events = SerialLineParser().feed(detection_block("Station_A", -64))
    dets = [e for e in events if e.kind == ParsedKind.DETECTION]
    assert len(dets) == 1
    d = dets[0]
    assert (d.station_id, d.child_id, d.mac, d.rssi) == ("Station_A", "AMAN_CHILD_001", "d4:e9:f4:b4:d8:96", -64)
    assert kinds(events)[0] == ParsedKind.SCAN_STARTED


def test_parses_station_b_detection():
    d = [e for e in SerialLineParser().feed(detection_block("Station_B", -61)) if e.kind == ParsedKind.DETECTION][0]
    assert d.station_id == "Station_B" and d.rssi == -61


def test_not_detected_message():
    assert kinds(SerialLineParser().feed(NOT_DETECTED)) == [ParsedKind.SCAN_STARTED, ParsedKind.NOT_DETECTED]


def test_byte_by_byte_partial_feed_gives_same_result():
    data = detection_block("Station_B", -70) + NOT_DETECTED
    p = SerialLineParser()
    events = []
    for i in range(len(data)):
        events += p.feed(data[i : i + 1])
    assert kinds(events) == [ParsedKind.SCAN_STARTED, ParsedKind.DETECTION, ParsedKind.SCAN_STARTED, ParsedKind.NOT_DETECTED]


def test_incomplete_line_is_buffered_until_newline():
    p = SerialLineParser()
    assert p.feed(b"Scanning for chi") == []
    assert kinds(p.feed(b"ld...\r\n")) == [ParsedKind.SCAN_STARTED]


def test_partial_block_when_port_opened_mid_message():
    data = b"MAC: d4:e9:f4:b4:d8:96\r\nRSSI: -64 dBm\r\n==============================\r\n" + detection_block()
    events = SerialLineParser().feed(data)
    assert kinds(events).count(ParsedKind.MALFORMED) == 2  # two orphan fields
    assert kinds(events).count(ParsedKind.DETECTION) == 1  # next full block still parsed


def test_back_to_back_blocks_in_one_scan():
    """Observed on real hardware: closing separator directly followed by an opening one."""
    block = (
        b"==============================\r\nCHILD DETECTED\r\nStation: Station_A\r\nChild ID: AMAN_CHILD_001\r\n"
        b"MAC: d4:e9:f4:b4:d8:96\r\nRSSI: -30 dBm\r\n==============================\r\n"
    )
    events = SerialLineParser().feed(b"Scanning for child...\r\n" + block + block)
    assert kinds(events).count(ParsedKind.DETECTION) == 2


def test_block_without_closing_separator_is_finalised_by_next_scan():
    data = (
        b"CHILD DETECTED\r\nStation: Station_A\r\nChild ID: AMAN_CHILD_001\r\nMAC: d4:e9:f4:b4:d8:96\r\nRSSI: -50 dBm\r\n"
        b"Scanning for child...\r\n"
    )
    events = SerialLineParser().feed(data)
    assert kinds(events) == [ParsedKind.DETECTION, ParsedKind.SCAN_STARTED]


def test_block_missing_rssi_is_malformed():
    data = b"CHILD DETECTED\r\nStation: Station_A\r\nChild ID: AMAN_CHILD_001\r\nMAC: d4:e9:f4:b4:d8:96\r\n=====\r\n"
    e = SerialLineParser().feed(data)[0]
    assert e.kind == ParsedKind.MALFORMED and "rssi" in e.reason


@pytest.mark.parametrize("bad", ["0", "5", "-127", "-200", "abc", "-6x4", ""])
def test_invalid_rssi_values_rejected(bad):
    events = SerialLineParser().feed(detection_block(rssi=bad))
    assert ParsedKind.DETECTION not in kinds(events)
    assert ParsedKind.MALFORMED in kinds(events)


@pytest.mark.parametrize("good", [-1, -30, -64, -100, -120])
def test_valid_rssi_range(good):
    assert validate_rssi(f"{good} dBm") == (good, None)


def test_invalid_mac_rejected():
    events = SerialLineParser().feed(detection_block(mac="zz:e9:f4:b4:d8"))
    assert ParsedKind.MALFORMED in kinds(events)


def test_boot_banner_identifies_station():
    p = SerialLineParser()
    events = p.feed(b"ets Jul 29 2019 12:21:46\r\nrst:0x1 (POWERON_RESET),boot:0x13\r\nentry 0x400805b4\r\nAMAN - Station B Starting\r\n")
    boots = [e for e in events if e.kind == ParsedKind.BOOT]
    assert boots and boots[0].station_id == "Station_B"
    assert all(e.kind in (ParsedKind.IGNORED, ParsedKind.BOOT) for e in events)


def test_reboot_inside_block_aborts_it():
    data = b"CHILD DETECTED\r\nStation: Station_A\r\nAMAN - Station A Starting\r\n"
    assert kinds(SerialLineParser().feed(data)) == [ParsedKind.MALFORMED, ParsedKind.BOOT]


def test_garbled_bytes_reported_as_malformed():
    p = SerialLineParser()
    events = p.feed(b"S\x19\xb9\xb9\xaeZ\x9d\n2%\x81c+\xc5l#.\xa9\xf8\n")
    assert ParsedKind.MALFORMED in kinds(events)
    assert p.garbled_lines >= 1


def test_very_long_line_without_newline_is_discarded():
    p = SerialLineParser(max_line_length=100)
    events = p.feed(b"x" * 500)
    assert kinds(events) == [ParsedKind.MALFORMED]
    assert kinds(p.feed(NOT_DETECTED)) == [ParsedKind.SCAN_STARTED, ParsedKind.NOT_DETECTED]


def test_child_transmitter_banner_detected():
    events = SerialLineParser().feed(b"======================\r\nAMAN CHILD BEACON\r\nBLE Broadcasting Started\r\n")
    assert ParsedKind.CHILD_BANNER in kinds(events)


def test_v2_heartbeat_line():
    e = SerialLineParser().feed(b"AMAN_HB station=Station_A seq=12 uptime_ms=5000 detected=1\r\n")[0]
    assert e.kind == ParsedKind.HEARTBEAT and e.station_id == "Station_A" and e.extra["seq"] == "12"


def test_normalize_station_id():
    assert normalize_station_id("A") == "Station_A"
    assert normalize_station_id("Station_B") == "Station_B"


def test_real_hardware_capture(fixtures_dir):
    """Recorded from the real Station A board (COM6) including boot output and a
    burst of thousands of 'Scanning' lines from a stuck scan loop."""
    data = (fixtures_dir / "station_a_boot_capture.log").read_bytes()
    p = SerialLineParser()
    events = []
    for i in range(0, len(data), 37):  # odd chunk size exercises partial lines
        events += p.feed(data[i : i + 37])
    c = Counter(e.kind for e in events)
    assert c[ParsedKind.BOOT] == 1
    assert c[ParsedKind.DETECTION] == 4
    assert c[ParsedKind.MALFORMED] == 0
    dets = [e for e in events if e.kind == ParsedKind.DETECTION]
    assert {d.station_id for d in dets} == {"Station_A"}
    assert all(-40 <= d.rssi <= -25 for d in dets)


# --- optional v2 firmware (firmware/v2) --------------------------------------
V2_OUTPUT = (
    "AMAN - Station B Starting\r\n"
    "AMAN_HB station=Station_B fw=2 uptime=0 scans=0 det=0 fails=0\r\n"
    + detection_block("Station_B", -71).decode()
    + "AMAN_HB station=Station_B fw=2 uptime=5 scans=2 det=1 fails=0\r\n"
    "Scanning for child...\r\n"
    "Child NOT detected in this scan\r\n"
    "AMAN_WARN station=Station_B msg=scan_failing_reinit_ble\r\n"
)


def test_v2_firmware_output_is_parsed():
    events = SerialLineParser().feed(V2_OUTPUT.encode())
    c = Counter(kinds(events))
    assert c[ParsedKind.BOOT] == 1
    assert c[ParsedKind.HEARTBEAT] == 2
    assert c[ParsedKind.DETECTION] == 1
    assert c[ParsedKind.MALFORMED] == 0
    hb = next(e for e in events if e.kind == ParsedKind.HEARTBEAT)
    assert hb.station_id == "Station_B" and hb.extra["fw"] == "2"
    det = next(e for e in events if e.kind == ParsedKind.DETECTION)
    assert det.station_id == "Station_B" and det.rssi == -71
    warn = events[-1]
    assert warn.kind == ParsedKind.IGNORED and warn.reason.startswith("Firmware warning")


def test_heartbeat_without_station_is_malformed():
    events = SerialLineParser().feed(b"AMAN_HB fw=2 uptime=3\n")
    assert kinds(events) == [ParsedKind.MALFORMED]
