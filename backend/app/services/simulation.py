"""Simulation data source (development / demonstration only).

Produces the same observation types as the serial source, tagged with
``DataMode.SIMULATION``, so the full pipeline (filtering, localization,
alerts, UI) can be exercised without hardware. It mimics the v3 station
firmware: continuous scanning, ~2-4 advertisements per 400 ms window, and one
aggregated (median) detection per window, or "not detected".

Simulated RSSI = A_sim - 10 * n_sim * log10(d) + Gaussian noise
(+ occasional multipath fade), where d is the true distance between the
virtual transmitter and each station. Because the true position can be
anywhere in 2-D (the operator drags it), the simulation also illustrates the
two-receiver limitation: the estimate is always projected onto the A-B line.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from dataclasses import dataclass
from typing import Callable

from .observations import (
    DataMode,
    LinkState,
    LinkStatus,
    Observation,
    ObservationKind,
    ObservationSink,
    StationDataSource,
)

WINDOW_S = 0.4  # v3 firmware reporting window
ADVERTS_PER_WINDOW = (2, 4)  # beacon advertises every 100-200 ms
DETECTION_FLOOR_DBM = -95.0


@dataclass
class SimGeometry:
    stations: dict[str, tuple[float, float]]  # station_id -> map (x, y)
    pair: tuple[str, str] | None
    physical_distance_m: float

    @property
    def meters_per_unit(self) -> float:
        if not self.pair:
            return 0.01
        (ax, ay), (bx, by) = self.stations[self.pair[0]], self.stations[self.pair[1]]
        span = math.hypot(bx - ax, by - ay)
        return self.physical_distance_m / span if span > 1e-6 else 0.01


class SimulationDataSource(StationDataSource):
    mode = DataMode.SIMULATION

    def __init__(self, geometry: Callable[[], SimGeometry], *, seed: int | None = None) -> None:
        self._geometry = geometry
        self._rng = random.Random(seed)
        self._sink: ObservationSink | None = None
        self._tasks: list[asyncio.Task] = []
        self.child_x: float | None = None
        self.child_y: float | None = None
        self.transmitter_on = True
        self.disconnected: set[str] = set()
        self.noise_db = 2.5
        self.fade_probability = 0.05
        self.rssi_at_1m = -59.0
        self.path_loss_exponent = 2.5
        self.autowalk = False
        self._walk_dir = 1.0
        self._walk_rel = 0.5
        self.started_at: float | None = None

    # ---------------------------------------------------------- lifecycle
    def start(self, sink: ObservationSink) -> None:
        self._sink = sink
        self.started_at = time.time()
        if self.child_x is None:
            self.set_preset("middle")
        loop = asyncio.get_running_loop()
        geo = self._geometry()
        for i, sid in enumerate(geo.stations):
            self._tasks.append(loop.create_task(self._station_loop(sid, phase=0.9 * i)))
        self._tasks.append(loop.create_task(self._walk_loop()))

    def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
        self._sink = None

    def link_statuses(self) -> dict[str, LinkStatus]:
        out = {}
        for sid in self._geometry().stations:
            if sid in self.disconnected:
                out[sid] = LinkStatus(sid, LinkState.OFFLINE, "SIM", "Simulated disconnection")
            else:
                out[sid] = LinkStatus(sid, LinkState.ONLINE, "SIM", "Simulated receiver", self.started_at)
        return out

    @property
    def has_receivers(self) -> bool:
        return True

    # ------------------------------------------------------------ control
    def set_position(self, x: float, y: float) -> None:
        self.child_x, self.child_y = float(x), float(y)
        self.autowalk = False

    def set_preset(self, name: str) -> None:
        geo = self._geometry()
        if not geo.pair:
            return
        rel = {"near_a": 0.08, "near_b": 0.92, "middle": 0.5, "quarter_a": 0.25, "quarter_b": 0.75}.get(name)
        if rel is None:
            raise ValueError(f"Unknown preset {name!r}")
        self._place_rel(rel)
        self.autowalk = False

    def _place_rel(self, rel: float, offset: float = 0.0) -> None:
        geo = self._geometry()
        assert geo.pair
        (ax, ay), (bx, by) = geo.stations[geo.pair[0]], geo.stations[geo.pair[1]]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        self.child_x = ax + rel * dx + nx * offset
        self.child_y = ay + rel * dy + ny * offset

    def true_distance_m(self, station_id: str) -> float | None:
        geo = self._geometry()
        if self.child_x is None or station_id not in geo.stations:
            return None
        sx, sy = geo.stations[station_id]
        return math.hypot(self.child_x - sx, self.child_y - sy) * geo.meters_per_unit

    def state(self) -> dict:
        geo = self._geometry()
        rel = None
        if geo.pair and self.child_x is not None:
            (ax, ay), (bx, by) = geo.stations[geo.pair[0]], geo.stations[geo.pair[1]]
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy or 1.0
            rel = ((self.child_x - ax) * dx + (self.child_y - ay) * dy) / l2
        return {
            "child_x": self.child_x,
            "child_y": self.child_y,
            "true_rel": rel,
            "true_distances_m": {sid: self.true_distance_m(sid) for sid in geo.stations},
            "transmitter_on": self.transmitter_on,
            "disconnected": sorted(self.disconnected),
            "noise_db": self.noise_db,
            "autowalk": self.autowalk,
            "rssi_at_1m": self.rssi_at_1m,
            "path_loss_exponent": self.path_loss_exponent,
        }

    # -------------------------------------------------------------- model
    def simulated_rssi(self, distance_m: float) -> float:
        d = max(distance_m, 0.1)
        rssi = self.rssi_at_1m - 10 * self.path_loss_exponent * math.log10(d)
        rssi += self._rng.gauss(0.0, self.noise_db)
        if self._rng.random() < self.fade_probability:
            rssi -= self._rng.uniform(6, 12)  # multipath fade / body shadowing
        return max(min(rssi, -20.0), -110.0)

    def _emit(self, obs: Observation) -> None:
        if self._sink is not None:
            self._sink.submit(obs)

    async def _station_loop(self, station_id: str, phase: float) -> None:
        await asyncio.sleep(phase * WINDOW_S)
        while True:
            await asyncio.sleep(WINDOW_S + self._rng.uniform(-0.03, 0.03))
            if station_id in self.disconnected:
                continue
            now = time.time()
            self._emit(Observation(station_id, ObservationKind.SCAN_STARTED, DataMode.SIMULATION, now, port="SIM"))
            dist = self.true_distance_m(station_id)
            samples: list[float] = []
            if self.transmitter_on and dist is not None:
                for _ in range(self._rng.randint(*ADVERTS_PER_WINDOW)):
                    rssi = self.simulated_rssi(dist)
                    if rssi > DETECTION_FLOOR_DBM:
                        samples.append(rssi)
            if samples:
                samples.sort()
                median = samples[len(samples) // 2] if len(samples) % 2 else (samples[len(samples) // 2 - 1] + samples[len(samples) // 2]) / 2
                self._emit(
                    Observation(
                        station_id,
                        ObservationKind.DETECTION,
                        DataMode.SIMULATION,
                        now,
                        rssi=int(round(median)),
                        mac="00:00:00:51:4d:01",  # clearly synthetic MAC
                        child_id="AMAN_CHILD_001",
                        port="SIM",
                    )
                )
            else:
                self._emit(Observation(station_id, ObservationKind.NOT_DETECTED, DataMode.SIMULATION, now, port="SIM"))

    async def _walk_loop(self) -> None:
        """Optional 'patrol' that walks the transmitter between the stations."""
        while True:
            await asyncio.sleep(0.25)
            if not self.autowalk:
                continue
            geo = self._geometry()
            if not geo.pair:
                continue
            step = 0.25 * 0.35 / max(geo.physical_distance_m, 0.5)  # ~0.35 m/s
            self._walk_rel += self._walk_dir * step
            if self._walk_rel >= 0.95 or self._walk_rel <= 0.05:
                self._walk_dir *= -1
                self._walk_rel = min(max(self._walk_rel, 0.05), 0.95)
            self._place_rel(self._walk_rel, offset=18 * math.sin(self._walk_rel * math.pi * 3))

    def start_autowalk(self) -> None:
        state = self.state()
        if state["true_rel"] is not None:
            self._walk_rel = min(max(state["true_rel"], 0.05), 0.95)
        self.autowalk = True
