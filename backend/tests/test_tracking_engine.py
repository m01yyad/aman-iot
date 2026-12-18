"""Tracking engine: missing readings, timeouts, disconnections, estimates."""

from __future__ import annotations

from app.services.observations import DataMode, LinkState, LinkStatus, Observation, ObservationKind
from app.services.tracking_engine import StationConfig, TrackingConfig, TrackingEngine
from app.services.tracking_service import detect_transitions

T0 = 1_000_000.0


def engine(**cfg) -> TrackingEngine:
    e = TrackingEngine(
        TrackingConfig(zone_confirm_count=cfg.pop("confirm", 1), **cfg),
        [StationConfig("Station_A", "Station A", 100, 400), StationConfig("Station_B", "Station B", 900, 400)],
        physical_distance_m=4.0,
    )
    set_links(e, a=True, b=True)
    return e


def set_links(e: TrackingEngine, a: bool = True, b: bool = True, receivers: bool = True) -> None:
    e.update_links(
        {
            "Station_A": LinkStatus("Station_A", LinkState.ONLINE if a else LinkState.OFFLINE, "COM6"),
            "Station_B": LinkStatus("Station_B", LinkState.ONLINE if b else LinkState.OFFLINE, "COM5"),
        },
        receivers,
    )


def det(station: str, rssi: int, t: float) -> Observation:
    return Observation(station, ObservationKind.DETECTION, DataMode.HARDWARE, t, rssi, "d4:e9:f4:b4:d8:96", "AMAN_CHILD_001")


def feed(e: TrackingEngine, a: int | None, b: int | None, t: float, n: int = 1) -> float:
    for i in range(n):
        if a is not None:
            e.ingest(det("Station_A", a, t))
        if b is not None:
            e.ingest(det("Station_B", b, t + 0.5))
        t += 2.5
    return t


def test_both_stations_fresh_gives_estimate_toward_stronger_station():
    e = engine()
    t = feed(e, -50, -75, T0, n=4)
    s = e.snapshot(t)
    assert s["status"] == "tracking"
    assert s["estimate"]["rel"] < 0.3
    assert s["estimate"]["x"] < 500  # toward Station A on the map
    assert s["zone"] == "near_a" and s["nearest_station"] == "Station_A"

    t = feed(e, -78, -48, t, n=12)
    s = e.snapshot(t)
    assert s["estimate"]["rel"] > 0.7 and s["zone"] == "near_b" and s["nearest_station"] == "Station_B"


def test_similar_signals_give_uncertain_central_estimate():
    e = engine()
    t = feed(e, -62, -63, T0, n=4)
    s = e.snapshot(t)
    assert 0.35 < s["estimate"]["rel"] < 0.65
    assert s["zone"] == "overlap"
    assert s["nearest_certain"] is False


def test_only_one_station_gives_coverage_not_position():
    e = engine()
    t = feed(e, -55, None, T0, n=3)
    s = e.snapshot(t)
    assert s["status"] == "partial"
    assert s["estimate"] is None
    assert s["zone"] == "coverage_a" and s["coverage"]["station_id"] == "Station_A"
    assert s["quality"] == "low"


def test_missing_reading_is_not_treated_as_zero():
    e = engine()
    feed(e, -60, None, T0, n=2)
    b = next(x for x in e.snapshot(T0 + 5)["stations"] if x["station_id"] == "Station_B")
    assert b["raw_rssi"] is None and b["smoothed_rssi"] is None and b["freshness"] == "none"


def test_stale_then_signal_lost_with_last_known_position_preserved():
    e = engine(fresh_timeout_s=5, lost_timeout_s=10)
    t = feed(e, -55, -70, T0, n=4)
    last = t - 2.5 + 0.5  # time of last detection (Station B)
    assert e.snapshot(last + 1)["status"] == "tracking"
    assert e.snapshot(last + 7)["status"] == "stale"
    lost = e.snapshot(last + 12)
    assert lost["status"] == "signal_lost"
    assert lost["estimate"] is None
    assert lost["last_known"] is not None and lost["last_known"]["rel"] < 0.5
    assert lost["last_seen"] is not None


def test_searching_before_first_detection():
    e = engine()
    assert e.snapshot(T0)["status"] == "searching"


def test_station_disconnection_excludes_its_readings():
    e = engine()
    t = feed(e, -55, -70, T0, n=3)
    set_links(e, a=True, b=False)
    s = e.snapshot(t)
    assert s["status"] == "partial"  # B's fresh reading is ignored while offline
    assert s["degraded"] is True


def test_all_receivers_offline_is_system_fault_not_missing_child():
    e = engine()
    t = feed(e, -55, -70, T0, n=3)
    set_links(e, a=False, b=False)
    s = e.snapshot(t)
    assert s["status"] == "system_fault"
    assert s["quality"] == "unavailable"


def test_no_receivers_selected():
    e = engine()
    set_links(e, a=False, b=False, receivers=False)
    assert e.snapshot(T0)["status"] == "no_receivers"


def test_trail_contains_only_real_estimates():
    e = engine()
    t = feed(e, -55, -70, T0, n=5)
    s = e.snapshot(t)
    # one estimate per detection while both are fresh: no interpolated points
    assert 1 <= len(s["trail"]) <= 10


def test_transitions_detected_lost_recovered():
    e = engine(fresh_timeout_s=5, lost_timeout_s=10)
    s0 = e.snapshot(T0)
    t = feed(e, -55, -70, T0, n=2)
    s1 = e.snapshot(t)
    ev = [x["event_type"] for x in detect_transitions(s0, s1)]
    assert "child_detected" in ev
    s2 = e.snapshot(t + 15)
    assert [x["event_type"] for x in detect_transitions(s1, s2)] == ["signal_lost"]
    t2 = feed(e, -55, -70, t + 20, n=1)
    s3 = e.snapshot(t2)
    assert "signal_recovered" in [x["event_type"] for x in detect_transitions(s2, s3)]


def test_transitions_station_disconnect_and_fault():
    e = engine()
    t = feed(e, -55, -70, T0, n=2)
    s1 = e.snapshot(t)
    set_links(e, a=False, b=False)
    s2 = e.snapshot(t)
    types = [x["event_type"] for x in detect_transitions(s1, s2)]
    assert types.count("station_disconnected") == 2 and "system_fault" in types
