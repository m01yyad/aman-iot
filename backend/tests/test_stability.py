"""Stability layer: nearest-station hysteresis, marker smoothing, stationary
detection, tested with synthetic (seeded, reproducible) RSSI streams.

Synthetic data only: these tests show the filters behave as designed on a
known noise model. They are not a measurement of real-world accuracy.
"""

from __future__ import annotations

import math
import random

import pytest

from app.services.observations import DataMode, LinkState, LinkStatus, Observation, ObservationKind
from app.services.stability import MotionConfig, NearestStationSelector, PositionSmoother
from app.services.tracking_engine import StationConfig, TrackingConfig, TrackingEngine

T0 = 2_000_000.0
UPM = 200.0  # map units per meter (A-B = 800 units = 4 m)
POS = {"Station_A": (100.0, 400.0), "Station_B": (900.0, 400.0), "Station_C": (500.0, 100.0)}
WINDOW_S = 0.4  # v3 firmware: one aggregated reading per station every ~400 ms


def engine3(**cfg) -> TrackingEngine:
    e = TrackingEngine(
        TrackingConfig(**cfg),
        [StationConfig(sid, sid.replace("_", " "), x, y) for sid, (x, y) in POS.items()],
        physical_distance_m=4.0,
    )
    e.update_links({sid: LinkStatus(sid, LinkState.ONLINE, "COM") for sid in POS}, True)
    return e


def det(station: str, rssi: float, t: float) -> Observation:
    return Observation(station, ObservationKind.DETECTION, DataMode.HARDWARE, t, int(round(rssi)), "d4:e9:f4:b4:d8:96", "AMAN_CHILD_001")


def synthetic_rssi(rng: random.Random, d_m: float, noise_db: float = 3.0, fade_p: float = 0.06) -> float:
    rssi = -59.0 - 25.0 * math.log10(max(d_m, 0.1)) + rng.gauss(0.0, noise_db)
    if rng.random() < fade_p:
        rssi -= rng.uniform(8, 15)  # multipath fade / body shadowing spike
    return max(min(rssi, -30.0), -100.0)


def run(e: TrackingEngine, path, seconds: float, seed: int = 7, t0: float = T0, stations=tuple(POS)):
    """Feed every station once per window (staggered); path(t) -> (x, y) in map units."""
    rng = random.Random(seed)
    frames = []
    t = t0
    while t < t0 + seconds:
        for i, sid in enumerate(stations):
            ts = t + i * WINDOW_S / len(stations)
            x, y = path(ts - t0)
            sx, sy = POS[sid]
            e.ingest(det(sid, synthetic_rssi(rng, math.hypot(x - sx, y - sy) / UPM), ts))
            snap = e.snapshot(ts)
            frames.append((ts - t0, snap, (x, y)))
        t += WINDOW_S
    return frames


def marker(snap):
    est = snap["estimate"]
    return (est["x"], est["y"]) if est else None


def path_length(points) -> float:
    return sum(math.dist(p, q) for p, q in zip(points, points[1:])) / UPM


# ---------------------------------------------------------------- selector unit
def test_selector_needs_margin_for_consecutive_cycles():
    s = NearestStationSelector(margin_db=8, confirm_cycles=3)
    s.observe(0, "A", {"A": -5.0, "B": -20.0})
    assert s.current == "A"
    # B 9 dB stronger for two cycles, then back below the margin: no switch
    for k in range(2):
        s.observe(k + 1, "A", {"A": -20.0, "B": -11.0})
        s.observe(k + 1.1, "B", {"A": -20.0, "B": -11.0})
    assert s.current == "A" and s.streak == 2 and s.uncertain
    s.observe(3, "A", {"A": -20.0, "B": -15.0})
    s.observe(3.1, "B", {"A": -20.0, "B": -15.0})
    assert s.current == "A" and s.streak == 0
    assert "only 5.0 dB stronger" in s.reason and s.uncertain  # ambiguous: keep A, flag it
    # three consecutive cycles with >= 8 dB: switch, with the reason recorded
    for k in range(3):
        s.observe(4 + k, "A", {"A": -20.0, "B": -11.0})
        s.observe(4.1 + k, "B", {"A": -20.0, "B": -11.0})
    assert s.current == "B"
    assert s.switches[0]["from"] == "A" and "3 consecutive cycles" in s.switches[0]["reason"]


def test_selector_counts_a_cycle_only_when_every_fresh_station_reported():
    s = NearestStationSelector(margin_db=8, confirm_cycles=3)
    s.observe(0, "A", {"A": -5.0, "B": -20.0})
    for k in range(5):  # only B keeps reporting: never a full cycle, no switch
        s.observe(1 + k, "B", {"A": -20.0, "B": -5.0})
    assert s.current == "A"


def test_selector_switches_immediately_when_current_station_loses_signal():
    s = NearestStationSelector()
    s.observe(0, "A", {"A": -5.0, "B": -9.0})
    s.observe(6, "B", {"B": -9.0}, lost_info="no detection for 6.0 s")
    assert s.current == "B" and "lost its signal" in s.switches[0]["reason"]


# ---------------------------------------------------------------- smoother unit
def test_smoother_speed_limit_prevents_teleporting():
    sm = PositionSmoother(MotionConfig(alpha=1.0, deadband_m=0.0, max_speed_mps=2.0))
    sm.update(0.0, 0.0, 0.0, True)
    last = (0.0, 0.0)
    for k in range(1, 6):
        p = sm.update(k * 0.4, 4.0, 0.0, False)  # raw jumps 4 m at once
        assert math.dist(p, last) <= 2.0 * 0.4 + 1e-9
        last = p
    assert sm.lag_m == pytest.approx(0.0, abs=1e-6)  # ... but it does arrive: not locked


def test_smoother_deadband_ignores_small_moves():
    sm = PositionSmoother(MotionConfig(alpha=1.0, deadband_m=0.25, max_speed_mps=0))
    sm.update(0.0, 1.0, 1.0, False)
    assert sm.update(0.4, 1.1, 1.05, False) == (1.0, 1.0) and sm.held
    assert sm.update(0.8, 1.5, 1.0, False) == (1.5, 1.0) and not sm.held


# ---------------------------------------------------------------- end to end
def test_stationary_between_stations_does_not_jump():
    """Transmitter fixed half-way between A and B (the hardest case: equal signals)."""
    e = engine3()
    frames = run(e, lambda t: (500.0, 400.0), seconds=120)
    sel = frames[-1][1]["selection"]
    assert len(sel["switches"]) == 1, sel["switches"]  # only the first selection, no flapping
    after = [f for f in frames if f[0] > 10]
    pts = [marker(f[1]) for f in after if marker(f[1])]
    raw = [(f[1]["estimate"]["raw_x"], f[1]["estimate"]["raw_y"]) for f in after if f[1]["estimate"]]
    cx = sorted(p[0] for p in pts)[len(pts) // 2]
    cy = sorted(p[1] for p in pts)[len(pts) // 2]
    assert max(math.dist(p, (cx, cy)) for p in pts) / UPM < 0.75
    assert path_length(pts) < 0.3 * path_length(raw)  # far calmer than the unsmoothed estimate
    stationary = sum(1 for f in after if f[1]["motion"]["stationary"]) / len(after)
    assert stationary > 0.5


def test_stationary_near_a_keeps_station_a():
    e = engine3()
    frames = run(e, lambda t: (250.0, 400.0), seconds=60, seed=3)
    snap = frames[-1][1]
    assert snap["nearest_station"] == "Station_A" and snap["zone"] == "near_a"
    assert len(snap["selection"]["switches"]) == 1


def test_walking_from_a_to_b_is_followed_without_teleporting():
    """Walk A -> B at 0.5 m/s (8 s), then stand near B."""

    def walk(t: float):
        rel = min(max((t - 5.0) * 0.5 / 4.0, 0.0), 1.0)
        return 150.0 + rel * 700.0, 400.0

    e = engine3()
    frames = run(e, walk, seconds=30, seed=11)
    final = frames[-1][1]
    assert final["nearest_station"] == "Station_B"
    reasons = [s["reason"] for s in final["selection"]["switches"]]
    assert any("stronger than Station_A" in r for r in reasons)
    assert len(reasons) <= 3
    # the marker really moved to the B side (not locked to A)
    assert final["estimate"]["x"] > 650
    # never faster than the speed limit since the marker last moved
    # (a deadband hold followed by a release is not a teleport)
    prev = None
    for t, snap, _ in frames:
        m = marker(snap)
        if m and prev and m != prev[1]:
            assert math.dist(m, prev[1]) / UPM <= 2.0 * (t - prev[0]) + 1e-6
            prev = (t, m)
        elif m and prev is None:
            prev = (t, m)
    # it moved while walking: motion was not classified stationary all along
    assert any(not f[1]["motion"]["stationary"] for f in frames if 6 < f[0] < 13)


def test_marker_resumes_after_long_stationary_period():
    """Stand still for 40 s at A's side, then move to B's side: tracking must resume."""

    def path(t: float):
        if t < 40:
            return 250.0, 400.0
        rel = min((t - 40) * 1.0 / 3.0, 1.0)  # 3 m at 1 m/s
        return 250.0 + rel * 600.0, 400.0

    e = engine3()
    frames = run(e, path, seconds=55, seed=5)
    at_40 = next(f for f in frames if f[0] >= 39.5)[1]
    assert at_40["motion"]["stationary"]
    end = frames[-1][1]
    assert end["estimate"]["x"] > 650 and end["nearest_station"] == "Station_B"


def test_station_lost_switches_with_reason():
    e = engine3(fresh_timeout_s=2.0, lost_timeout_s=6.0)
    frames = run(e, lambda t: (200.0, 400.0), seconds=10, seed=2)
    assert frames[-1][1]["nearest_station"] == "Station_A"
    t_end = T0 + 10
    frames = run(e, lambda t: (200.0, 400.0), seconds=6, seed=4, t0=t_end, stations=("Station_B", "Station_C"))
    snap = frames[-1][1]
    assert snap["nearest_station"] in ("Station_B", "Station_C")
    assert "lost its signal" in snap["selection"]["switches"][0]["reason"]


def test_diagnostics_fields_present():
    e = engine3()
    snap = run(e, lambda t: (500.0, 300.0), seconds=5)[-1][1]
    st = snap["stations"][0]
    for key in ("raw_rssi", "median_rssi", "smoothed_rssi", "distance_m", "age_s", "rate_hz", "level_db", "rejected_outliers"):
        assert key in st
    assert st["rate_hz"] == pytest.approx(1 / WINDOW_S, rel=0.25)
    assert snap["selection"]["reason"] and snap["motion"]["active"]
    assert snap["estimate"]["lag_m"] is not None and snap["estimate"]["raw_x"] is not None


def test_old_stored_filter_settings_are_upgraded_once(tmp_path):
    import time as _time

    from app.config import RuntimeSettings
    from app.database import Database
    from app.models import AppSetting
    from app.services.settings_store import SettingsStore

    db = Database(tmp_path / "s.db")
    db.create_all()
    old = {**RuntimeSettings().model_dump(), "ema_alpha": 0.35, "median_window": 1, "outlier_db": 15.0, "lost_timeout_s": 12.0}
    old.pop("settings_version")
    with db.session() as s:
        s.add(AppSetting(key="runtime", value=old, updated_at=_time.time()))
    st = SettingsStore(db).get()
    assert (st.ema_alpha, st.median_window, st.outlier_db) == (0.2, 5, 8.0)
    assert st.lost_timeout_s == 12.0  # unrelated operator choices are kept
    # after the upgrade, the operator can choose other values again and they stick
    store = SettingsStore(db)
    store.update({"ema_alpha": 0.4})
    assert SettingsStore(db).get().ema_alpha == 0.4
