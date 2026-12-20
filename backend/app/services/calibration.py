"""Calibration wizard logic.

Step 1 (reference): place the transmitter exactly 1 m from a station and
collect >= 20 raw RSSI samples. The median becomes that station's
``rssi_at_1m`` (A in the path-loss model).

Step 2 (optional, path-loss exponent): place the transmitter at a known
distance d (e.g. 3 m) and collect samples again. Then
``n = (A - RSSI_d) / (10 * log10(d))``.

Raw (unsmoothed) samples are used; the median is robust to occasional
multipath fades.
"""

from __future__ import annotations

import math
import statistics
import time
from dataclasses import dataclass, field
from typing import Any

from .observations import Observation, ObservationKind

MIN_SAMPLES = 20  # median of at least 20 raw samples at the known distance
NO_SAMPLE_WARNING_S = 12.0


@dataclass
class CalibrationSession:
    station_id: str
    mode: str
    distance_m: float = 1.0
    target_samples: int = 20
    started_at: float = field(default_factory=time.time)
    samples: list[int] = field(default_factory=list)
    sample_times: list[float] = field(default_factory=list)
    status: str = "collecting"  # collecting | complete | cancelled | applied

    @property
    def kind(self) -> str:
        return "reference_1m" if abs(self.distance_m - 1.0) < 1e-6 else "path_loss"


def quality_for(std_db: float | None, count: int) -> str:
    if count < MIN_SAMPLES:
        return "insufficient"
    if std_db is None:
        return "insufficient"
    if std_db <= 2.5:
        return "good"
    if std_db <= 5.0:
        return "fair"
    return "poor"


def path_loss_exponent(rssi_at_1m: float, rssi_at_d: float, distance_m: float) -> float:
    if distance_m <= 1.0:
        raise ValueError("Distance must be greater than 1 m to estimate the path-loss exponent")
    return (rssi_at_1m - rssi_at_d) / (10.0 * math.log10(distance_m))


class CalibrationService:
    def __init__(self) -> None:
        self.session: CalibrationSession | None = None

    def start(self, station_id: str, mode: str, distance_m: float = 1.0, target_samples: int = 20) -> CalibrationSession:
        if target_samples < MIN_SAMPLES:
            raise ValueError(f"At least {MIN_SAMPLES} samples are required")
        if distance_m <= 0:
            raise ValueError("Distance must be positive")
        self.session = CalibrationSession(station_id, mode, distance_m, target_samples)
        return self.session

    def cancel(self) -> None:
        if self.session and self.session.status == "collecting":
            self.session.status = "cancelled"

    def clear(self) -> None:
        self.session = None

    def ingest(self, obs: Observation) -> bool:
        s = self.session
        if not s or s.status != "collecting" or obs.station_id != s.station_id:
            return False
        if obs.kind != ObservationKind.DETECTION or obs.rssi is None or obs.mode.value != s.mode:
            return False
        s.samples.append(obs.rssi)
        s.sample_times.append(obs.timestamp)
        if len(s.samples) >= s.target_samples:
            s.status = "complete"
        return True

    def stats(self) -> dict[str, Any] | None:
        s = self.session
        if not s or not s.samples:
            return None
        vals = s.samples
        return {
            "median": statistics.median(vals),
            "mean": round(statistics.fmean(vals), 2),
            "std_db": round(statistics.pstdev(vals), 2) if len(vals) > 1 else 0.0,
            "min": min(vals),
            "max": max(vals),
        }

    def status(self, *, now: float | None = None, station_online: bool = True, current_rssi_at_1m: float | None = None) -> dict[str, Any] | None:
        s = self.session
        if not s:
            return None
        now = now or time.time()
        st = self.stats()
        count = len(s.samples)
        warnings: list[str] = []
        if not station_online:
            warnings.append("The selected station is not online. Check its USB connection.")
        last = s.sample_times[-1] if s.sample_times else s.started_at
        if s.status == "collecting" and now - last > NO_SAMPLE_WARNING_S:
            warnings.append("No detections received recently. Is the transmitter powered on and at the marked distance?")
        if st and st["std_db"] > 5:
            warnings.append("High signal variation. Keep the transmitter still and avoid people or objects between it and the station.")
        if st and s.kind == "reference_1m" and st["median"] > -35:
            warnings.append("Signal unusually strong for 1 m. Make sure the transmitter is really 1 m away, not touching the station.")
        if s.status in ("complete", "cancelled") and count < MIN_SAMPLES:
            warnings.append(f"Insufficient samples: at least {MIN_SAMPLES} are required.")
        result: dict[str, Any] = {
            "station_id": s.station_id,
            "mode": s.mode,
            "kind": s.kind,
            "distance_m": s.distance_m,
            "status": s.status,
            "target_samples": s.target_samples,
            "count": count,
            "progress": min(1.0, count / s.target_samples),
            "samples": list(s.samples),
            "stats": st,
            "quality": quality_for(st["std_db"] if st else None, count),
            "warnings": warnings,
            "elapsed_s": round(now - s.started_at, 1),
            "proposed": None,
        }
        if st and count >= MIN_SAMPLES:
            if s.kind == "reference_1m":
                result["proposed"] = {"rssi_at_1m": float(st["median"])}
            elif current_rssi_at_1m is not None:
                try:
                    n = path_loss_exponent(current_rssi_at_1m, float(st["median"]), s.distance_m)
                    result["proposed"] = {"path_loss_exponent": round(n, 3)}
                    if not 1.2 <= n <= 6.0:
                        warnings.append(f"Computed exponent n={n:.2f} is outside the plausible range 1.2-6.0. Re-check the distance and the 1 m reference.")
                except ValueError as exc:
                    warnings.append(str(exc))
        return result
