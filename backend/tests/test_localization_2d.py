"""2-D localization with a third receiver (Station C) and the laptop BLE receiver."""

from __future__ import annotations

import asyncio
import math
import time

import pytest

from app.services.ble_scanner import CHILD_SERVICE_UUID, LaptopBleScanner, matches_child
from app.services.localization import Anchor, anchors_span_2d, estimate_distance, trilaterate
from app.services.observations import DataMode, LinkState, LinkStatus, Observation, ObservationKind
from app.services.tracking_engine import StationConfig, TrackingConfig, TrackingEngine

T0 = 1_000_000.0
A1M, N = -59.0, 2.5


def rssi_at(d_m: float) -> int:
    """Noise-free RSSI for a distance under the default path-loss model."""
    return int(round(A1M - 10 * N * math.log10(max(d_m, 0.05))))


# --------------------------------------------------------------- pure math
def test_trilaterate_recovers_point_from_exact_distances():
    stations = [(0.0, 0.0), (4.0, 0.0), (2.0, -3.0)]
    true = (1.2, -1.0)
    anchors = [Anchor(x, y, math.hypot(true[0] - x, true[1] - y), 0.3) for x, y in stations]
    pos = trilaterate(anchors)
    assert pos is not None
    assert pos.x == pytest.approx(true[0], abs=1e-3)
    assert pos.y == pytest.approx(true[1], abs=1e-3)
    assert pos.residual_rms < 1e-3
    assert 0 < pos.sigma < 1.0


def test_trilaterate_with_inconsistent_circles_stays_bounded_and_widens_sigma():
    stations = [(0.0, 0.0), (4.0, 0.0), (2.0, -3.0)]
    exact = trilaterate([Anchor(x, y, 2.0, 0.3) for x, y in stations])
    noisy = trilaterate([Anchor(0, 0, 0.5, 0.3), Anchor(4, 0, 0.5, 0.3), Anchor(2, -3, 0.5, 0.3)])
    assert exact is not None and noisy is not None
    assert -1 < noisy.x < 5 and -4 < noisy.y < 1
    assert noisy.sigma > exact.sigma  # circles that do not meet -> larger uncertainty


def test_collinear_or_too_few_receivers_give_no_2d_position():
    assert trilaterate([Anchor(0, 0, 1, 0.3), Anchor(4, 0, 3, 0.3)]) is None
    assert trilaterate([Anchor(0, 0, 1, 0.3), Anchor(2, 0, 1, 0.3), Anchor(4, 0, 3, 0.3)]) is None
    assert not anchors_span_2d([(0, 0), (2, 0.1), (4, 0)])
    assert anchors_span_2d([(0, 0), (2, 1.5), (4, 0)])


# ------------------------------------------------------------------ engine
# Map: A (100,400), B (900,400) = 4 m apart -> 200 map units per meter. C at (500,0) = 2 m off the line.
UPM = 200.0
POS = {"Station_A": (100.0, 400.0), "Station_B": (900.0, 400.0), "Station_C": (500.0, 0.0)}


def engine3(online_c: bool = True) -> TrackingEngine:
    e = TrackingEngine(
        TrackingConfig(zone_confirm_count=1),
        [StationConfig(sid, sid.replace("_", " "), x, y) for sid, (x, y) in POS.items()],
        physical_distance_m=4.0,
    )
    links = {sid: LinkStatus(sid, LinkState.ONLINE, "COM") for sid in ("Station_A", "Station_B")}
    if online_c:
        links["Station_C"] = LinkStatus("Station_C", LinkState.ONLINE, "Laptop Bluetooth")
    e.update_links(links, True)
    return e


def det(station: str, rssi: int, t: float) -> Observation:
    return Observation(station, ObservationKind.DETECTION, DataMode.HARDWARE, t, rssi, "d4:e9:f4:b4:d8:96", "AMAN_CHILD_001")


def feed_point(e: TrackingEngine, x: float, y: float, t: float, n: int = 6, stations=tuple(POS)) -> float:
    for _ in range(n):
        for i, sid in enumerate(stations):
            sx, sy = POS[sid]
            e.ingest(det(sid, rssi_at(math.hypot(x - sx, y - sy) / UPM), t + 0.3 * i))
        t += 2.5
    return t


def test_three_fresh_receivers_give_2d_position_off_the_ab_line():
    e = engine3()
    true = (500.0, 200.0)  # 1 m off the A-B line, 1 m from C
    t = feed_point(e, *true, T0)
    s = e.snapshot(t)
    assert s["status"] == "tracking"
    assert s["localization"] == "2d"
    est = s["estimate"]
    assert est["method"] == "2d"
    err_m = math.hypot(est["x"] - true[0], est["y"] - true[1]) / UPM
    assert err_m < 0.35  # only integer-dBm rounding error here
    assert est["sigma_xy_m"] > 0
    assert set(est["stations_used"]) == set(POS)
    assert s["trail"][-1]["x"] == pytest.approx(est["x"], abs=0.2)


def test_near_third_station_zone():
    e = engine3()
    t = feed_point(e, 500.0, 60.0, T0)  # 0.3 m from C
    s = e.snapshot(t)
    assert s["zone"] == "near_c"
    assert s["nearest_station"] == "Station_C" and s["nearest_certain"]
    assert s["zone_stations"] == {"a": "Station_A", "b": "Station_B", "c": "Station_C"}


def test_third_station_stale_falls_back_to_line_with_reason():
    e = engine3()
    t = feed_point(e, 500.0, 200.0, T0, n=3)
    t = feed_point(e, 500.0, 200.0, t + 6, n=2, stations=("Station_A", "Station_B"))
    s = e.snapshot(t)
    assert s["status"] == "tracking"
    assert s["estimate"]["method"] == "line"
    assert any("Third receiver" in r for r in s["quality_reasons"])


def test_only_third_station_fresh_is_partial_coverage_c():
    e = engine3()
    e.ingest(det("Station_C", -55, T0))
    s = e.snapshot(T0 + 1)
    assert s["status"] == "partial"
    assert s["zone"] == "coverage_c"
    assert s["coverage"]["station_id"] == "Station_C"


def test_offline_third_station_is_not_counted():
    e = engine3(online_c=False)
    t = feed_point(e, 300.0, 400.0, T0, stations=("Station_A", "Station_B"))
    s = e.snapshot(t)
    assert s["total_receivers"] == 2 and not s["degraded"]
    assert s["estimate"]["method"] == "line"
    c = next(st for st in s["stations"] if st["station_id"] == "Station_C")
    assert c["in_use"] is False and c["zone_letter"] == "c"


def test_2d_can_be_disabled():
    e = engine3()
    e.update_config(TrackingConfig(zone_confirm_count=1, enable_2d=False))
    t = feed_point(e, 500.0, 200.0, T0)
    assert e.snapshot(t)["estimate"]["method"] == "line"


# ------------------------------------------------------- laptop BLE scanner
class Sink:
    def __init__(self) -> None:
        self.obs: list[Observation] = []

    def submit(self, o: Observation) -> None:
        self.obs.append(o)


def test_child_matching_rules():
    assert matches_child("AA:BB", "AMAN_CHILD_001", [], child_name="AMAN_CHILD_001", target_mac=None)
    assert matches_child("AA:BB", None, [CHILD_SERVICE_UUID.upper()], child_name="AMAN_CHILD_001", target_mac=None)
    assert not matches_child("AA:BB", "Phone", [], child_name="AMAN_CHILD_001", target_mac=None)
    # a configured MAC filter wins over the name
    assert not matches_child("AA:BB", "AMAN_CHILD_001", [], child_name="AMAN_CHILD_001", target_mac="cc:dd")
    assert matches_child("CC:DD", None, [], child_name="AMAN_CHILD_001", target_mac="cc:dd")


def test_scan_window_emits_one_median_detection_or_not_detected():
    sc = LaptopBleScanner()
    sink = Sink()
    sc._sink = sink
    sc.open_window()
    for r in (-50, -60, -52, -127, 0):  # -127 / 0 are "no RSSI" values and are ignored
        sc.on_advertisement("D4:E9:F4:B4:D8:96", "AMAN_CHILD_001", [], r)
    sc.on_advertisement("11:22:33:44:55:66", "SomeoneElse", [], -40)  # not the child
    assert sc.close_window() == -52
    sc.open_window()
    assert sc.close_window() is None
    kinds = [o.kind for o in sink.obs]
    assert kinds == [ObservationKind.SCAN_STARTED, ObservationKind.DETECTION, ObservationKind.SCAN_STARTED, ObservationKind.NOT_DETECTED]
    d = sink.obs[1]
    assert d.station_id == "Station_C" and d.mode == DataMode.HARDWARE and d.rssi == -52 and d.mac == "d4:e9:f4:b4:d8:96"


class FakeScanner:
    def __init__(self, cb, fail: bool = False) -> None:
        self.cb, self.fail, self.started = cb, fail, False

    async def start(self) -> None:
        if self.fail:
            raise OSError("The device is not ready for use")
        self.started = True
        asyncio.get_running_loop().call_later(0.05, self.cb, "D4:E9:F4:B4:D8:96", "AMAN_CHILD_001", [], -48)

    async def stop(self) -> None:
        self.started = False


def wait_for(cond, timeout: float = 3.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_scanner_thread_reports_detections_and_link_state():
    sc = LaptopBleScanner(window_s=0.3, scanner_factory=lambda cb: FakeScanner(cb))
    sink = Sink()
    sc.start(sink)
    try:
        assert wait_for(lambda: any(o.kind == ObservationKind.DETECTION for o in sink.obs))
        assert sc.link_statuses()["Station_C"].state == LinkState.ONLINE
        assert sc.status()["last_rssi"] == -48
    finally:
        sc.stop()
    assert not sc.running and sc.link_statuses() == {}


def test_scanner_reports_error_when_bluetooth_is_off():
    sc = LaptopBleScanner(window_s=0.3, scanner_factory=lambda cb: FakeScanner(cb, fail=True))
    sc.start(Sink())
    try:
        assert wait_for(lambda: sc.state == LinkState.ERROR)
        assert "Turn Bluetooth on" in sc.message
        assert sc.link_statuses()["Station_C"].operational is False
    finally:
        sc.stop()


def test_rssi_helper_matches_model():
    assert estimate_distance(rssi_at(2.0)) == pytest.approx(2.0, rel=0.1)
