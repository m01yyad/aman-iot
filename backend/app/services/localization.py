"""RSSI signal processing and constrained 1-D relative localization.

All functions here are pure (no I/O, no clock) so they can be unit-tested
without ESP32 hardware.

Important limitation (made explicit in the UI as well): with only **two**
receivers, RSSI cannot determine an arbitrary 2-D position. Every point on a
circle around each station produces the same reading, and two circles
intersect in two points (or not at all, given RSSI noise). We therefore
estimate a *relative position on the line segment between Station A and
Station B* and draw it on that line.
"""

from __future__ import annotations

import math
import statistics
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

MIN_DISTANCE_M = 0.05
MAX_DISTANCE_M = 200.0


# --------------------------------------------------------------------------
# Filtering
# --------------------------------------------------------------------------
def ema(current: float, previous: float | None, alpha: float) -> float:
    """Exponential moving average: alpha*current + (1-alpha)*previous."""
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1]")
    if previous is None:
        return float(current)
    return alpha * current + (1.0 - alpha) * previous


@dataclass
class FilterResult:
    smoothed: float
    accepted: bool  # False when the sample was held back as a suspected outlier
    median_input: float


@dataclass
class RssiFilter:
    """Median window (optional) + outlier gate + EMA.

    * ``median_window`` = 1 disables the median stage (default; keeps the
      marker responsive at ~1 sample / 2.5 s). 3 or 5 removes single spikes.
    * A sample that jumps more than ``outlier_db`` away from the current
      smoothed value is held back once. If the next sample confirms the jump
      (also far away, same direction) both are accepted: it was a real move,
      not a multipath spike.
    """

    alpha: float = 0.35
    median_window: int = 1
    outlier_db: float = 15.0
    smoothed: float | None = None
    _window: deque[float] = field(default_factory=lambda: deque(maxlen=1))
    _held: float | None = None

    def __post_init__(self) -> None:
        self._window = deque(maxlen=max(1, int(self.median_window)))

    def reset(self) -> None:
        self.smoothed = None
        self._window.clear()
        self._held = None

    def update(self, rssi: float) -> FilterResult:
        self._window.append(float(rssi))
        value = statistics.median(self._window)
        if self.smoothed is None:
            self.smoothed = value
            return FilterResult(self.smoothed, True, value)

        jump = value - self.smoothed
        if self.outlier_db > 0 and abs(jump) > self.outlier_db:
            if self._held is None or (self._held - self.smoothed) * jump <= 0:
                self._held = value  # first suspicious sample: hold it back
                return FilterResult(self.smoothed, False, value)
            # confirmed by a second sample in the same direction
            held, self._held = self._held, None
            self.smoothed = ema(held, self.smoothed, self.alpha)
        else:
            self._held = None
        self.smoothed = ema(value, self.smoothed, self.alpha)
        return FilterResult(self.smoothed, True, value)


def std_dev(values: list[float]) -> float:
    return statistics.pstdev(values) if len(values) >= 2 else 0.0


# --------------------------------------------------------------------------
# Distance and relative position
# --------------------------------------------------------------------------
def estimate_distance(rssi: float, rssi_at_1m: float = -59.0, path_loss_exponent: float = 2.5) -> float:
    """Log-distance path-loss model: d = 10 ^ ((A - RSSI) / (10 n)).

    Clamped to a sane range so extreme readings cannot produce zero/inf.
    """
    if path_loss_exponent <= 0:
        raise ValueError("path-loss exponent must be positive")
    d = 10.0 ** ((rssi_at_1m - rssi) / (10.0 * path_loss_exponent))
    return min(max(d, MIN_DISTANCE_M), MAX_DISTANCE_M)


def distance_sigma(distance: float, rssi_sigma_db: float, path_loss_exponent: float) -> float:
    """First-order error propagation: sigma_d = d * ln(10)/(10 n) * sigma_rssi."""
    return distance * math.log(10) / (10.0 * path_loss_exponent) * rssi_sigma_db


def relative_position(d_a: float, d_b: float) -> float:
    """rel = dA / (dA + dB) in [0, 1]; 0 = at Station A, 1 = at Station B.

    Guarded against invalid inputs (no division by zero).
    """
    if not (math.isfinite(d_a) and math.isfinite(d_b)):
        return 0.5
    d_a = max(d_a, MIN_DISTANCE_M)
    d_b = max(d_b, MIN_DISTANCE_M)
    return min(max(d_a / (d_a + d_b), 0.0), 1.0)


def relative_position_sigma(d_a: float, d_b: float, sigma_a: float, sigma_b: float) -> float:
    """Propagate distance uncertainty into the relative position."""
    s = max(d_a, MIN_DISTANCE_M) + max(d_b, MIN_DISTANCE_M)
    return math.sqrt((d_b * sigma_a) ** 2 + (d_a * sigma_b) ** 2) / (s * s)


def project_on_segment(rel: float, ax: float, ay: float, bx: float, by: float) -> tuple[float, float]:
    """child = A + rel * (B - A)."""
    rel = min(max(rel, 0.0), 1.0)
    return ax + rel * (bx - ax), ay + rel * (by - ay)


# --------------------------------------------------------------------------
# Zone classification with hysteresis
# --------------------------------------------------------------------------
class Zone(str, Enum):
    NEAR_A = "near_a"
    NEAR_B = "near_b"
    OVERLAP = "overlap"  # similar signal strength: uncertain / overlapping coverage
    COVERAGE_A = "coverage_a"  # only Station A currently receives the beacon
    COVERAGE_B = "coverage_b"
    UNKNOWN = "unknown"


@dataclass
class ZoneClassifier:
    """Classifies the RSSI difference (A - B) with hysteresis.

    * candidate NEAR_A when diff >= threshold, NEAR_B when diff <= -threshold;
    * leaving a NEAR zone requires the difference to fall below
      ``threshold - hysteresis_db`` (a dead band against flicker);
    * a new zone is only adopted after ``confirm_count`` consecutive
      evaluations agree (repeated evidence).
    """

    threshold_db: float = 6.0
    hysteresis_db: float = 2.0
    confirm_count: int = 3
    zone: Zone = Zone.UNKNOWN
    _candidate: Zone | None = None
    _streak: int = 0

    def candidate_for(self, diff_db: float) -> Zone:
        t, h = self.threshold_db, self.hysteresis_db
        if self.zone == Zone.NEAR_A and diff_db >= t - h:
            return Zone.NEAR_A
        if self.zone == Zone.NEAR_B and diff_db <= -(t - h):
            return Zone.NEAR_B
        if diff_db >= t:
            return Zone.NEAR_A
        if diff_db <= -t:
            return Zone.NEAR_B
        return Zone.OVERLAP

    def update(self, diff_db: float) -> Zone:
        return self._propose(self.candidate_for(diff_db))

    def force(self, zone: Zone) -> Zone:
        """Single-station coverage / unknown states need no hysteresis."""
        self.zone = zone
        self._candidate, self._streak = None, 0
        return zone

    def _propose(self, cand: Zone) -> Zone:
        if cand == self.zone:
            self._candidate, self._streak = None, 0
            return self.zone
        # Coming from a non-comparative state: adopt immediately.
        if self.zone in (Zone.UNKNOWN, Zone.COVERAGE_A, Zone.COVERAGE_B):
            return self.force(cand)
        if cand == self._candidate:
            self._streak += 1
        else:
            self._candidate, self._streak = cand, 1
        if self._streak >= self.confirm_count:
            return self.force(cand)
        return self.zone


# --------------------------------------------------------------------------
# Quality
# --------------------------------------------------------------------------
class Quality(str, Enum):
    GOOD = "good"
    MODERATE = "moderate"
    LOW = "low"
    UNAVAILABLE = "unavailable"


_ORDER = [Quality.UNAVAILABLE, Quality.LOW, Quality.MODERATE, Quality.GOOD]


def assess_quality(
    *,
    fresh_count: int,
    operational_count: int,
    ages_s: list[float],
    std_devs_db: list[float],
    sample_counts: list[int],
    calibrated: bool,
    fresh_timeout_s: float,
) -> tuple[Quality, list[str]]:
    """Qualitative estimate quality with human-readable reasons.

    No statistical accuracy percentages are fabricated: this is a rule-based
    label derived from receiver availability, freshness, stability and
    calibration status.
    """
    reasons: list[str] = []
    if fresh_count == 0:
        return Quality.UNAVAILABLE, ["No fresh detections"]
    level = 3
    if fresh_count == 1:
        level = 1
        reasons.append("Only one receiver currently detects the beacon (coverage only, no position)")
    if operational_count < 2:
        level = min(level, 1)
        reasons.append("Not all receivers are operational")
    if ages_s and max(ages_s) > fresh_timeout_s * 0.6:
        level -= 1
        reasons.append("Readings are getting old")
    worst_std = max(std_devs_db) if std_devs_db else 0.0
    if worst_std > 6:
        level -= 2
        reasons.append(f"Unstable signal (std dev {worst_std:.1f} dB)")
    elif worst_std > 3.5:
        level -= 1
        reasons.append(f"Fluctuating signal (std dev {worst_std:.1f} dB)")
    if sample_counts and min(sample_counts) < 4:
        level -= 1
        reasons.append("Few samples collected so far")
    if not calibrated:
        level = min(level, 2)
        reasons.append("Path-loss parameters are uncalibrated defaults")
    level = max(1, min(3, level))
    if not reasons:
        reasons.append("Both receivers fresh and stable")
    return _ORDER[level], reasons
