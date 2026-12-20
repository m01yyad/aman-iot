"""Stability layer on top of the RSSI localization: nearest-station hysteresis
and position smoothing with stationary detection.

Pure and clock-free (``now`` is passed in), like the rest of the localization
code, so it is unit-tested with synthetic RSSI streams.

Design rules (from the stability requirements):

* never switch the nearest station on a slightly stronger reading;
* never lock the marker: real, sustained movement always gets through;
  smoothing may delay it, and that delay is reported (``lag_m``) and added
  to the uncertainty shown on the map instead of being hidden.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any


# --------------------------------------------------------------------------
# Nearest-station selection with hysteresis
# --------------------------------------------------------------------------
@dataclass
class NearestStationSelector:
    """Keeps the selected (nearest) station stable.

    ``observe`` is called for every new detection with the *calibrated* signal
    level of every fresh station (filtered RSSI minus that station's 1 m
    reference, so stations with different radios are comparable).

    * A **measurement cycle** completes once every fresh station has delivered
      a new sample since the previous cycle; decisions are only taken at the
      end of a cycle, so one fast station cannot "vote" several times.
    * A competitor must be at least ``margin_db`` stronger than the current
      station for ``confirm_cycles`` consecutive cycles before switching.
    * When the current station is no longer fresh (signal lost / receiver
      offline), the strongest fresh station is taken over immediately.
    * Ambiguous readings keep the previous station and mark it uncertain:
      another station is stronger (but not yet by the margin), or within
      half the margin of it.
    """

    margin_db: float = 8.0
    confirm_cycles: int = 3
    current: str | None = None
    candidate: str | None = None
    streak: int = 0
    uncertain: bool = True
    reason: str = "No detections yet"
    margin_now_db: float | None = None
    cycles: int = 0
    switches: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=25))
    _updated: set[str] = field(default_factory=set)

    def reset(self) -> None:
        self.current, self.candidate, self.streak = None, None, 0
        self.uncertain, self.reason, self.margin_now_db = True, "Reset", None
        self._updated.clear()

    def _switch(self, now: float, to: str, reason: str) -> None:
        self.switches.appendleft({"t": now, "from": self.current, "to": to, "reason": reason})
        self.current, self.candidate, self.streak = to, None, 0
        self.reason = reason

    def observe(self, now: float, station_id: str, levels: dict[str, float], lost_info: str | None = None) -> None:
        """Register a new sample from *station_id*; *levels* covers the fresh stations only."""
        if not levels:
            return
        self._updated.add(station_id)
        best = max(levels, key=levels.get)  # type: ignore[arg-type]

        if self.current is None or self.current not in levels:
            if self.current is None:
                reason = f"First detection: {best} strongest"
            else:
                reason = f"{self.current} lost its signal ({lost_info or 'not fresh'}): switched to strongest fresh station {best}"
            self._switch(now, best, reason)
            self._updated = {station_id}
            self.uncertain = len(levels) > 1 and self._ambiguous(levels)
            self.margin_now_db = None
            return

        if not set(levels) <= self._updated:
            return  # cycle not complete yet: wait for every fresh station
        self._updated.clear()
        self.cycles += 1

        cur = self.current
        others = {sid: lvl for sid, lvl in levels.items() if sid != cur}
        if not others:
            self.candidate, self.streak, self.margin_now_db = None, 0, None
            self.uncertain = False
            self.reason = f"{cur} is the only fresh station"
            return
        best = max(others, key=others.get)  # type: ignore[arg-type]
        margin = levels[best] - levels[cur]  # > 0: the strongest competitor is stronger than the current station
        self.margin_now_db = round(margin, 1)
        if margin <= 0:
            self.candidate, self.streak = None, 0
            self.uncertain = self._ambiguous(levels)
            self.reason = f"{cur} strongest, {-margin:.1f} dB ahead of {best}" + (" (less than half the switch margin)" if self.uncertain else "")
            return

        if margin >= self.margin_db:
            if self.candidate == best:
                self.streak += 1
            else:
                self.candidate, self.streak = best, 1
            if self.streak >= self.confirm_cycles:
                self._switch(now, best, f"{best} stronger than {cur} by {margin:.1f} dB for {self.streak} consecutive cycles")
                self.uncertain = self._ambiguous(levels)
                return
            self.uncertain = True
            self.reason = f"Holding {cur}: {best} stronger by {margin:.1f} dB ({self.streak}/{self.confirm_cycles} cycles)"
            return

        self.candidate, self.streak = None, 0
        self.uncertain = True
        self.reason = f"Holding {cur}: {best} only {margin:.1f} dB stronger (switch needs {self.margin_db:g} dB)"

    def _ambiguous(self, levels: dict[str, float]) -> bool:
        cur = self.current
        if cur is None or cur not in levels:
            return True
        return any(sid != cur and levels[cur] - lvl < self.margin_db / 2 for sid, lvl in levels.items())

    def view(self) -> dict[str, Any]:
        return {
            "station": self.current,
            "certain": not self.uncertain,
            "candidate": self.candidate,
            "streak": self.streak,
            "confirm_cycles": self.confirm_cycles,
            "margin_db": self.margin_db,
            "margin_now_db": self.margin_now_db,
            "reason": self.reason,
            "cycles": self.cycles,
            "switches": list(self.switches)[:15],
        }


# --------------------------------------------------------------------------
# Position smoothing, deadband, speed limit and stationary detection
# --------------------------------------------------------------------------
@dataclass
class MotionConfig:
    alpha: float = 0.35  # fraction of the gap to the raw estimate closed per 0.5 s
    deadband_m: float = 0.25
    max_speed_mps: float = 2.0  # brisk walk / child running; caps teleporting between stations
    stationary_window_s: float = 3.0
    stationary_spread_m: float = 0.5
    stationary_rssi_db: float = 3.0
    stationary_factor: float = 0.3  # smoothing multiplier while stationary (smaller = calmer)
    moving_confirm: int = 3  # consecutive estimates far from the marker = real movement
    reset_after_s: float = 10.0  # gap after which the next estimate starts fresh


REF_DT_S = 0.5


@dataclass
class PositionSmoother:
    """Raw estimate (meters) -> smoothed, speed-limited, deadbanded marker."""

    config: MotionConfig = field(default_factory=MotionConfig)
    x: float | None = None  # internal smoothed position
    y: float | None = None
    disp_x: float | None = None  # what the map shows
    disp_y: float | None = None
    t_last: float | None = None
    stationary: bool = False
    held: bool = False
    speed_limited: bool = False
    spread_m: float | None = None
    raw_x: float | None = None
    raw_y: float | None = None
    _raw: deque[tuple[float, float, float]] = field(default_factory=lambda: deque(maxlen=200))
    _moving_streak: int = 0

    def reset(self) -> None:
        self.x = self.y = self.disp_x = self.disp_y = self.t_last = None
        self.stationary = self.held = self.speed_limited = False
        self.spread_m = None
        self._raw.clear()
        self._moving_streak = 0

    @property
    def lag_m(self) -> float | None:
        if self.disp_x is None or self.raw_x is None:
            return None
        return math.hypot(self.raw_x - self.disp_x, self.raw_y - self.disp_y)  # type: ignore[operator]

    def _spread(self, now: float) -> float | None:
        pts = [(x, y) for t, x, y in self._raw if now - t <= self.config.stationary_window_s]
        if len(pts) < 4:
            return None
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        return math.sqrt(sum((p[0] - mx) ** 2 + (p[1] - my) ** 2 for p in pts) / len(pts))

    def update(self, now: float, raw_x: float, raw_y: float, signal_stable: bool) -> tuple[float, float]:
        c = self.config
        self.raw_x, self.raw_y = raw_x, raw_y
        self._raw.append((now, raw_x, raw_y))
        if self.x is None or self.t_last is None or now - self.t_last > c.reset_after_s or now < self.t_last:
            self.x, self.y = raw_x, raw_y
            self.disp_x, self.disp_y = raw_x, raw_y
            self.t_last = now
            self.stationary = self.held = self.speed_limited = False
            self._moving_streak = 0
            self.spread_m = None
            return raw_x, raw_y
        dt = max(now - self.t_last, 1e-3)
        self.t_last = now

        # --- stationary detection -------------------------------------------
        self.spread_m = self._spread(now)
        far = math.hypot(raw_x - self.disp_x, raw_y - self.disp_y)  # type: ignore[operator]
        if self.stationary:
            self._moving_streak = self._moving_streak + 1 if far > max(2 * c.deadband_m, c.stationary_spread_m) else 0
            if self._moving_streak >= c.moving_confirm or (self.spread_m is not None and self.spread_m > 2 * c.stationary_spread_m):
                self.stationary = False
                self._moving_streak = 0
        elif self.spread_m is not None and self.spread_m < c.stationary_spread_m and signal_stable:
            self.stationary = True
            self._moving_streak = 0

        # --- smoothing + speed limit ------------------------------------------
        alpha = c.alpha * (c.stationary_factor if self.stationary else 1.0)
        alpha = 1.0 - (1.0 - min(max(alpha, 0.0), 1.0)) ** (dt / REF_DT_S)
        sx, sy = (raw_x - self.x) * alpha, (raw_y - self.y) * alpha  # type: ignore[operator]
        step = math.hypot(sx, sy)
        max_step = c.max_speed_mps * dt if c.max_speed_mps > 0 else math.inf
        self.speed_limited = step > max_step
        if self.speed_limited:
            sx, sy = sx * max_step / step, sy * max_step / step
        self.x, self.y = self.x + sx, self.y + sy  # type: ignore[operator]

        # --- deadband ----------------------------------------------------------
        band = c.deadband_m * (2.0 if self.stationary else 1.0)
        if math.hypot(self.x - self.disp_x, self.y - self.disp_y) >= band:  # type: ignore[operator]
            self.disp_x, self.disp_y = self.x, self.y
            self.held = False
        else:
            self.held = True
        return self.disp_x, self.disp_y  # type: ignore[return-value]

    def view(self) -> dict[str, Any]:
        lag = self.lag_m
        return {
            "stationary": self.stationary,
            "held_by_deadband": self.held,
            "speed_limited": self.speed_limited,
            "lag_m": None if lag is None else round(lag, 2),
            "spread_m": None if self.spread_m is None else round(self.spread_m, 2),
        }
