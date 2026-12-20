"""RSSI signal processing, 1-D relative localization and 2-D trilateration.

All functions here are pure (no I/O, no clock) so they can be unit-tested
without ESP32 hardware.

Important limitation (made explicit in the UI as well): with only **two**
receivers, RSSI cannot determine an arbitrary 2-D position. Every point on a
circle around each station produces the same reading, and two circles
intersect in two points (or not at all, given RSSI noise). We therefore
estimate a *relative position on the line segment between Station A and
Station B* and draw it on that line. When a third receiver that is not on
the A-B line also detects the beacon, :func:`trilaterate` gives a 2-D
position (weighted least squares), still limited by RSSI noise.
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


MAD_TO_SIGMA = 1.4826  # MAD * 1.4826 estimates the standard deviation of normal noise


@dataclass
class FilterResult:
    smoothed: float | None
    accepted: bool  # False when the sample was rejected as an isolated spike
    median: float | None  # rolling median of the accepted samples
    reason: str | None = None  # why a sample was rejected / why the window was reset


@dataclass
class RssiFilter:
    """Per-station RSSI filter: MAD spike rejection -> rolling median -> EMA.

    1. **Outlier rejection (median absolute deviation).** A sample is compared
       with the median of the last ``history_len`` raw samples. It is an
       outlier when it deviates by more than ``max(mad_k * 1.4826 * MAD,
       outlier_db)``; the dB floor keeps tiny MADs (very steady signal) from
       rejecting ordinary 2-3 dB jitter. An *isolated* outlier is dropped.
       ``sustain_count`` consecutive outliers in the same direction are a real
       change (the person moved): they are accepted and the windows restart at
       the new level, so sustained movement is never filtered away.
    2. **Rolling median** of the last ``median_window`` accepted samples.
    3. **EMA** of that median with ``alpha``.

    ``mad_k`` = 0 disables stage 1, ``median_window`` = 1 disables stage 2.
    """

    alpha: float = 0.2
    median_window: int = 5
    outlier_db: float = 8.0
    mad_k: float = 3.0
    sustain_count: int = 2
    history_len: int = 9
    smoothed: float | None = None
    median: float | None = None
    _accepted: deque[float] = field(default_factory=deque)
    _history: deque[float] = field(default_factory=deque)
    _streak: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._accepted = deque(maxlen=max(1, int(self.median_window)))
        self._history = deque(maxlen=max(3, int(self.history_len)))

    def reset(self) -> None:
        self.smoothed = None
        self.median = None
        self._accepted.clear()
        self._history.clear()
        self._streak.clear()

    def outlier_threshold(self) -> float | None:
        """Current rejection threshold in dB (None while too few samples)."""
        if self.mad_k <= 0 or len(self._history) < 4:
            return None
        center = statistics.median(self._history)
        mad = statistics.median(abs(h - center) for h in self._history)
        return max(self.mad_k * MAD_TO_SIGMA * mad, self.outlier_db)

    def update(self, rssi: float) -> FilterResult:
        x = float(rssi)
        reason: str | None = None
        threshold = self.outlier_threshold()
        if threshold is not None:
            center = statistics.median(self._history)
            dev = x - center
            if abs(dev) > threshold:
                if self._streak and (self._streak[-1] - center) * dev <= 0:
                    self._streak.clear()  # direction changed: not the same sustained shift
                self._streak.append(x)
                if len(self._streak) < max(1, self.sustain_count):
                    return FilterResult(self.smoothed, False, self.median, f"spike {dev:+.0f} dB from median (limit {threshold:.0f} dB)")
                # Sustained shift: restart both windows at the new level (EMA keeps the transition smooth).
                shift = list(self._streak)
                self._streak.clear()
                self._history.clear()
                self._history.extend(shift)
                self._accepted.clear()
                self._accepted.extend(shift[:-1])
                reason = f"sustained change {dev:+.0f} dB accepted"
                self._accepted.append(x)
                self.median = statistics.median(self._accepted)
                self.smoothed = ema(self.median, self.smoothed, self.alpha)
                return FilterResult(self.smoothed, True, self.median, reason)
            self._streak.clear()
        self._history.append(x)
        self._accepted.append(x)
        self.median = statistics.median(self._accepted)
        self.smoothed = ema(self.median, self.smoothed, self.alpha)
        return FilterResult(self.smoothed, True, self.median, reason)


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
# 2-D localization (three or more receivers)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Anchor:
    """One receiver for 2-D localization, all in meters."""

    x: float
    y: float
    distance: float  # estimated distance to the transmitter
    sigma: float  # 1-sigma uncertainty of that distance


@dataclass(frozen=True)
class Position2D:
    x: float
    y: float
    sigma: float  # isotropic 1-sigma radius in meters
    residual_rms: float  # how well the distance circles agree (meters)


def anchors_span_2d(points: list[tuple[float, float]], min_offset: float = 0.3) -> bool:
    """True when the points are not (nearly) collinear.

    Uses the largest perpendicular offset of any point from the line through
    the two points that are farthest apart.
    """
    if len(points) < 3:
        return False
    best, pa, pb = -1.0, points[0], points[1]
    for i, p in enumerate(points):
        for q in points[i + 1 :]:
            d = math.hypot(q[0] - p[0], q[1] - p[1])
            if d > best:
                best, pa, pb = d, p, q
    if best < 1e-9:
        return False
    ux, uy = (pb[0] - pa[0]) / best, (pb[1] - pa[1]) / best
    offset = max(abs((p[0] - pa[0]) * uy - (p[1] - pa[1]) * ux) for p in points)
    return offset >= min_offset


def weighted_centroid(anchors: list[Anchor]) -> tuple[float, float]:
    """Centroid of the receivers weighted by 1/d^2 (closer receiver pulls harder)."""
    ws = [1.0 / max(a.distance, MIN_DISTANCE_M) ** 2 for a in anchors]
    total = sum(ws)
    return sum(w * a.x for w, a in zip(ws, anchors)) / total, sum(w * a.y for w, a in zip(ws, anchors)) / total


def trilaterate(anchors: list[Anchor], max_iter: int = 30) -> Position2D | None:
    """Weighted least-squares trilateration (Gauss-Newton).

    Minimises sum_i ((|p - s_i| - d_i) / sigma_i)^2, starting from the
    weighted centroid. The 1-sigma radius comes from the covariance
    (J^T W J)^-1, inflated when the circles disagree more than their
    sigmas explain. Returns None when the geometry cannot fix a 2-D point
    (fewer than three receivers, or receivers on one line).
    """
    if len(anchors) < 3 or not anchors_span_2d([(a.x, a.y) for a in anchors]):
        return None
    x, y = weighted_centroid(anchors)
    weights = [1.0 / max(a.sigma, 0.05) ** 2 for a in anchors]

    def normal_equations(px: float, py: float):
        h11 = h12 = h22 = g1 = g2 = chi2 = 0.0
        for a, w in zip(anchors, weights):
            dx, dy = px - a.x, py - a.y
            rng = max(math.hypot(dx, dy), 1e-6)
            jx, jy = dx / rng, dy / rng
            r = rng - a.distance
            h11 += w * jx * jx
            h12 += w * jx * jy
            h22 += w * jy * jy
            g1 += w * jx * r
            g2 += w * jy * r
            chi2 += w * r * r
        return h11, h12, h22, g1, g2, chi2

    for _ in range(max_iter):
        h11, h12, h22, g1, g2, _chi2 = normal_equations(x, y)
        lam = 1e-3 * (h11 + h22)  # light damping keeps steps sane near a receiver
        a11, a22 = h11 + lam, h22 + lam
        det = a11 * a22 - h12 * h12
        if det <= 1e-12:
            break
        sx = -(a22 * g1 - h12 * g2) / det
        sy = -(-h12 * g1 + a11 * g2) / det
        step = math.hypot(sx, sy)
        if step > 2.0:  # trust region: never jump more than 2 m per iteration
            sx, sy = sx * 2.0 / step, sy * 2.0 / step
        x, y = x + sx, y + sy
        if step < 1e-4:
            break

    h11, h12, h22, _g1, _g2, chi2 = normal_equations(x, y)
    det = h11 * h22 - h12 * h12
    if det <= 1e-12 or not (math.isfinite(x) and math.isfinite(y)):
        return None
    cxx, cyy = h22 / det, h11 / det
    sigma = math.sqrt(max((cxx + cyy) / 2.0, 0.0))
    dof = len(anchors) - 2
    if dof > 0:
        sigma *= math.sqrt(max(1.0, chi2 / dof))
    rms = math.sqrt(sum((math.hypot(x - a.x, y - a.y) - a.distance) ** 2 for a in anchors) / len(anchors))
    return Position2D(x, y, sigma, rms)


# --------------------------------------------------------------------------
# Zone classification with hysteresis
# --------------------------------------------------------------------------
class Zone(str, Enum):
    NEAR_A = "near_a"
    NEAR_B = "near_b"
    OVERLAP = "overlap"  # similar signal strength: uncertain / overlapping coverage
    COVERAGE_A = "coverage_a"  # only Station A currently receives the beacon
    COVERAGE_B = "coverage_b"
    NEAR_C = "near_c"  # third receiver (2-D layout)
    COVERAGE_C = "coverage_c"
    UNKNOWN = "unknown"


COVERAGE_ZONES = (Zone.COVERAGE_A, Zone.COVERAGE_B, Zone.COVERAGE_C)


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

    def propose(self, zone: Zone) -> Zone:
        """Propose a zone decided elsewhere (2-D estimate), with the same confirmation rule."""
        return self._propose(zone)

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
        if self.zone == Zone.UNKNOWN or self.zone in COVERAGE_ZONES:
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
        reasons.append("All receivers fresh and stable" if fresh_count > 2 else "Both receivers fresh and stable")
    return _ORDER[level], reasons
