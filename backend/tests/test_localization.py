"""Signal processing and localization algorithms (pure functions)."""

from __future__ import annotations

import math

import pytest

from app.services.localization import (
    Quality,
    RssiFilter,
    Zone,
    ZoneClassifier,
    assess_quality,
    ema,
    estimate_distance,
    project_on_segment,
    relative_position,
)


def test_ema_formula():
    assert ema(-60, None, 0.35) == -60
    assert ema(-70, -60, 0.35) == pytest.approx(0.35 * -70 + 0.65 * -60)
    with pytest.raises(ValueError):
        ema(-60, -60, 0)


def test_filter_smooths_noise():
    f = RssiFilter(alpha=0.35)
    for v in [-60, -64, -58, -62, -60, -61]:
        out = f.update(v)
    assert -62 < out.smoothed < -59


def test_filter_rejects_isolated_spike_and_accepts_sustained_change():
    f = RssiFilter(alpha=0.35, median_window=1, outlier_db=8, mad_k=3)
    for v in [-60, -61, -60, -59, -60]:
        f.update(v)
    before = f.smoothed
    r = f.update(-90)  # single spike (multipath fade)
    assert not r.accepted and r.smoothed == before and "spike" in r.reason
    r = f.update(-60)  # back to normal: spike discarded
    assert r.accepted and r.smoothed == pytest.approx(-60, abs=0.5)
    f.update(-85)
    r = f.update(-86)  # second sample in the same direction: real movement
    assert r.accepted and "sustained" in r.reason and r.smoothed < -65
    for _ in range(6):
        r = f.update(-85)
    assert r.accepted and r.smoothed < -80  # the filter follows the new level


def test_median_window_removes_spike():
    f = RssiFilter(alpha=1.0, median_window=3, outlier_db=0)
    for v in [-60, -60, -95]:
        r = f.update(v)
    assert r.smoothed == -60


def test_distance_model():
    assert estimate_distance(-59, -59, 2.5) == pytest.approx(1.0)
    assert estimate_distance(-84, -59, 2.5) == pytest.approx(10.0)
    assert estimate_distance(-54, -59, 2.0) == pytest.approx(10 ** (-5 / 20))
    # Stronger signal -> shorter distance.
    assert estimate_distance(-50) < estimate_distance(-70)
    # Clamped against absurd values.
    assert estimate_distance(0) >= 0.05 and estimate_distance(-200) <= 200
    with pytest.raises(ValueError):
        estimate_distance(-60, -59, 0)


def test_relative_position_direction():
    assert relative_position(1.0, 1.0) == pytest.approx(0.5)
    d_a = estimate_distance(-50)
    d_b = estimate_distance(-75)
    assert relative_position(d_a, d_b) < 0.3  # stronger A -> toward A
    assert relative_position(d_b, d_a) > 0.7  # stronger B -> toward B


@pytest.mark.parametrize("d_a,d_b", [(0, 0), (math.inf, 1), (math.nan, 2), (-1, -1)])
def test_relative_position_never_divides_by_zero(d_a, d_b):
    rel = relative_position(d_a, d_b)
    assert 0.0 <= rel <= 1.0


def test_projection_on_segment():
    assert project_on_segment(0.0, 100, 200, 500, 200) == (100, 200)
    assert project_on_segment(0.25, 100, 200, 500, 600) == (200, 300)
    assert project_on_segment(2.0, 0, 0, 10, 0) == (10, 0)  # clamped to the segment


def test_zone_thresholds():
    z = ZoneClassifier(threshold_db=6, hysteresis_db=2, confirm_count=1)
    assert z.update(8) == Zone.NEAR_A
    assert z.update(-8) == Zone.NEAR_B
    assert z.update(1) == Zone.OVERLAP


def test_zone_requires_repeated_evidence():
    z = ZoneClassifier(threshold_db=6, hysteresis_db=2, confirm_count=3)
    assert z.update(0) == Zone.OVERLAP  # first classification adopted immediately
    assert z.update(9) == Zone.OVERLAP
    assert z.update(9) == Zone.OVERLAP
    assert z.update(9) == Zone.NEAR_A  # third consecutive agreement
    assert z.update(1) == Zone.NEAR_A  # one contrary reading does not switch
    assert z.update(9) == Zone.NEAR_A


def test_zone_hysteresis_dead_band():
    z = ZoneClassifier(threshold_db=6, hysteresis_db=2, confirm_count=1)
    assert z.update(7) == Zone.NEAR_A
    assert z.update(4.5) == Zone.NEAR_A  # still above 6 - 2 = 4 dB
    assert z.update(3.0) == Zone.OVERLAP


def test_quality_levels():
    q, _ = assess_quality(fresh_count=0, operational_count=2, ages_s=[], std_devs_db=[], sample_counts=[], calibrated=True, fresh_timeout_s=5)
    assert q == Quality.UNAVAILABLE
    q, _ = assess_quality(fresh_count=2, operational_count=2, ages_s=[1, 1], std_devs_db=[1.5, 2], sample_counts=[8, 8], calibrated=True, fresh_timeout_s=5)
    assert q == Quality.GOOD
    q, reasons = assess_quality(fresh_count=2, operational_count=2, ages_s=[1, 1], std_devs_db=[1.5, 2], sample_counts=[8, 8], calibrated=False, fresh_timeout_s=5)
    assert q == Quality.MODERATE and any("uncalibrated" in r for r in reasons)
    q, _ = assess_quality(fresh_count=2, operational_count=2, ages_s=[1, 1], std_devs_db=[8, 2], sample_counts=[8, 8], calibrated=True, fresh_timeout_s=5)
    assert q == Quality.LOW
    q, _ = assess_quality(fresh_count=1, operational_count=2, ages_s=[1], std_devs_db=[1], sample_counts=[8], calibrated=True, fresh_timeout_s=5)
    assert q == Quality.LOW
