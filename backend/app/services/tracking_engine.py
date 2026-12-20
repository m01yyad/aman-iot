"""Stateful tracking engine: observations in, tracking snapshot out.

The engine owns per-station signal state (filters, freshness, history), the
zone classifier and the current/last-known estimate. It has no I/O and takes
``now`` explicitly, so signal-loss timeouts and stale-data handling are fully
testable without real time passing or real hardware.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .localization import (
    Anchor,
    Position2D,
    Quality,
    RssiFilter,
    Zone,
    ZoneClassifier,
    assess_quality,
    distance_sigma,
    estimate_distance,
    project_on_segment,
    relative_position,
    relative_position_sigma,
    std_dev,
    trilaterate,
    anchors_span_2d,
)
from .observations import LinkState, LinkStatus, Observation, ObservationKind


class TrackingStatus(str, Enum):
    NO_RECEIVERS = "no_receivers"  # monitoring not started (no ports selected)
    SYSTEM_FAULT = "system_fault"  # receivers configured but none operational
    SEARCHING = "searching"  # receivers OK, beacon never detected yet
    TRACKING = "tracking"  # A and B fresh -> position estimate (2-D when a third receiver is fresh too)
    PARTIAL = "partial"  # A and B not both fresh, some receiver fresh -> coverage only
    STALE = "stale"  # last detection 5-10 s ago
    SIGNAL_LOST = "signal_lost"  # receivers OK, no detection for > lost timeout


DETECTED_STATUSES = {TrackingStatus.TRACKING, TrackingStatus.PARTIAL}


@dataclass
class TrackingConfig:
    ema_alpha: float = 0.35
    median_window: int = 1
    outlier_db: float = 15.0
    fresh_timeout_s: float = 5.0
    lost_timeout_s: float = 10.0
    zone_threshold_db: float = 6.0
    zone_hysteresis_db: float = 2.0
    zone_confirm_count: int = 3
    trail_length: int = 40
    stability_window: int = 8
    min_rssi_sigma_db: float = 2.0
    enable_2d: bool = True  # use a third receiver (if fresh) for a 2-D position
    near_ratio: float = 0.6  # 2-D zone: "near X" when dist(X) <= ratio * dist(next nearest)


@dataclass
class StationConfig:
    station_id: str
    name: str
    map_x: float
    map_y: float
    rssi_at_1m: float = -59.0
    path_loss_exponent: float = 2.5
    calibrated: bool = False
    coverage_radius_m: float = 2.0


@dataclass
class StationTrack:
    station_id: str
    filter: RssiFilter
    last_detection_ts: float | None = None
    last_raw: int | None = None
    last_mac: str | None = None
    last_scan_ts: float | None = None
    last_boot_ts: float | None = None
    detections: int = 0
    not_detected: int = 0
    rejected: int = 0
    recent_raw: deque[float] = field(default_factory=lambda: deque(maxlen=8))
    history: deque[tuple[float, int, float]] = field(default_factory=lambda: deque(maxlen=900))

    @property
    def smoothed(self) -> float | None:
        return self.filter.smoothed


def _r(value: float | None, nd: int = 2) -> float | None:
    return None if value is None else round(value, nd)


class TrackingEngine:
    def __init__(
        self,
        config: TrackingConfig | None = None,
        stations: list[StationConfig] | None = None,
        physical_distance_m: float = 4.0,
        child_id: str = "AMAN_CHILD_001",
    ) -> None:
        self.config = config or TrackingConfig()
        self.stations: dict[str, StationConfig] = {}
        self.tracks: dict[str, StationTrack] = {}
        self.physical_distance_m = physical_distance_m
        self.child_id = child_id
        self.child_mac: str | None = None
        self.links: dict[str, LinkStatus] = {}
        self.has_receivers = False
        self.classifier = self._new_classifier()
        self.estimate: dict[str, Any] | None = None
        self.last_known: dict[str, Any] | None = None  # last 2-station position estimate
        self.last_zone: dict[str, Any] | None = None  # most recent zone (incl. single-station coverage)
        self.trail: deque[dict[str, float]] = deque(maxlen=self.config.trail_length)
        self.ever_detected = False
        for s in stations or []:
            self.upsert_station(s)

    # ------------------------------------------------------------ config
    def _new_classifier(self) -> ZoneClassifier:
        c = self.config
        return ZoneClassifier(c.zone_threshold_db, c.zone_hysteresis_db, c.zone_confirm_count)

    def _new_filter(self) -> RssiFilter:
        c = self.config
        return RssiFilter(alpha=c.ema_alpha, median_window=c.median_window, outlier_db=c.outlier_db)

    def update_config(self, config: TrackingConfig) -> None:
        old = self.config
        self.config = config
        for t in self.tracks.values():
            t.filter.alpha = config.ema_alpha
            t.filter.outlier_db = config.outlier_db
            if old.median_window != config.median_window:
                smoothed = t.filter.smoothed
                t.filter = self._new_filter()
                t.filter.smoothed = smoothed
            if t.recent_raw.maxlen != config.stability_window:
                t.recent_raw = deque(t.recent_raw, maxlen=config.stability_window)
        self.classifier.threshold_db = config.zone_threshold_db
        self.classifier.hysteresis_db = config.zone_hysteresis_db
        self.classifier.confirm_count = config.zone_confirm_count
        if self.trail.maxlen != config.trail_length:
            self.trail = deque(self.trail, maxlen=config.trail_length)

    def upsert_station(self, station: StationConfig) -> None:
        self.stations[station.station_id] = station
        self._track(station.station_id)

    def set_physical_distance(self, meters: float) -> None:
        self.physical_distance_m = max(0.1, float(meters))

    def update_links(self, links: dict[str, LinkStatus], has_receivers: bool) -> None:
        self.links = links
        self.has_receivers = has_receivers

    def _track(self, station_id: str) -> StationTrack:
        t = self.tracks.get(station_id)
        if t is None:
            t = StationTrack(station_id, self._new_filter(), recent_raw=deque(maxlen=self.config.stability_window))
            self.tracks[station_id] = t
        return t

    @property
    def pair(self) -> tuple[str, str] | None:
        """The two stations used for relative localization (first two configured)."""
        ids = list(self.stations)
        return (ids[0], ids[1]) if len(ids) >= 2 else None

    @property
    def third(self) -> str | None:
        """The first station outside the A-B pair (Station C in a 2-D layout)."""
        pair = self.pair or ()
        return next((sid for sid in self.stations if sid not in pair), None)

    def zone_letter(self, station_id: str) -> str | None:
        pair = self.pair or ()
        if len(pair) == 2 and station_id == pair[0]:
            return "a"
        if len(pair) == 2 and station_id == pair[1]:
            return "b"
        if station_id == self.third:
            return "c"
        return None

    def zone_stations(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for sid in self.stations:
            letter = self.zone_letter(sid)
            if letter:
                out[letter] = sid
        return out

    def _coverage_zone(self, station_id: str) -> Zone:
        return {"a": Zone.COVERAGE_A, "b": Zone.COVERAGE_B, "c": Zone.COVERAGE_C}.get(self.zone_letter(station_id) or "", Zone.UNKNOWN)

    def _near_zone(self, station_id: str) -> Zone:
        return {"a": Zone.NEAR_A, "b": Zone.NEAR_B, "c": Zone.NEAR_C}.get(self.zone_letter(station_id) or "", Zone.OVERLAP)

    @property
    def meters_per_unit(self) -> float:
        """Map scale, from the A-B map span and the physical A-B distance."""
        pair = self.pair
        if not pair:
            return 0.01
        a, b = self.stations[pair[0]], self.stations[pair[1]]
        span = math.hypot(b.map_x - a.map_x, b.map_y - a.map_y)
        return self.physical_distance_m / span if span > 1e-6 else 0.01

    def in_use(self, station_id: str) -> bool:
        """A-B are always part of the system; extra stations only while they have a live link."""
        if station_id in (self.pair or ()):
            return True
        link = self.links.get(station_id)
        return bool(link and link.state != LinkState.OFFLINE)

    def fresh_stations(self, now: float) -> list[str]:
        return [s for s in self.stations if self.is_operational(s) and self.is_fresh(s, now)]

    def can_locate_2d(self) -> bool:
        mpu = self.meters_per_unit
        pts = [(st.map_x * mpu, st.map_y * mpu) for sid, st in self.stations.items() if self.in_use(sid)]
        return self.config.enable_2d and anchors_span_2d(pts)

    def _distance(self, station_id: str) -> float | None:
        st, t = self.stations.get(station_id), self.tracks.get(station_id)
        if not st or not t or t.smoothed is None:
            return None
        return estimate_distance(t.smoothed, st.rssi_at_1m, st.path_loss_exponent)

    def _best_fresh(self, fresh_ids: list[str]) -> str | None:
        """The fresh station that is estimated to be closest to the transmitter."""
        ranked = [(d, sid) for sid in fresh_ids if (d := self._distance(sid)) is not None]
        return min(ranked)[1] if ranked else (fresh_ids[0] if fresh_ids else None)

    def _position_2d(self, fresh_ids: list[str]) -> Position2D | None:
        """Trilaterate from all fresh receivers, in meters, clamped near the receivers."""
        mpu = self.meters_per_unit
        anchors = []
        for sid in fresh_ids:
            st, t = self.stations[sid], self.tracks[sid]
            d = self._distance(sid)
            if d is None:
                continue
            sig = max(distance_sigma(d, self._sigma(t), st.path_loss_exponent), 0.15)
            anchors.append(Anchor(st.map_x * mpu, st.map_y * mpu, d, sig))
        pos = trilaterate(anchors)
        if pos is None:
            return None
        xs, ys = [a.x for a in anchors], [a.y for a in anchors]
        margin = max(1.0, 0.25 * max(max(xs) - min(xs), max(ys) - min(ys)))
        x = min(max(pos.x, min(xs) - margin), max(xs) + margin)
        y = min(max(pos.y, min(ys) - margin), max(ys) + margin)
        return Position2D(x, y, min(max(pos.sigma, 0.2), 5.0), pos.residual_rms)

    def _zone_2d(self, x_m: float, y_m: float) -> Zone:
        """Near the closest receiver when clearly closer to it than to the next one."""
        mpu = self.meters_per_unit
        ranked = sorted(
            (math.hypot(st.map_x * mpu - x_m, st.map_y * mpu - y_m), sid)
            for sid, st in self.stations.items()
            if self.in_use(sid)
        )
        if len(ranked) < 2:
            return Zone.OVERLAP
        (d1, nearest), (d2, _) = ranked[0], ranked[1]
        current = self.classifier.zone
        ratio = self.config.near_ratio
        if current == self._near_zone(nearest) and current != Zone.OVERLAP:
            ratio += 0.1  # hysteresis: stay near X a little longer
        return self._near_zone(nearest) if d1 <= ratio * d2 else Zone.OVERLAP

    def is_operational(self, station_id: str) -> bool:
        link = self.links.get(station_id)
        return bool(link and link.operational)

    def is_fresh(self, station_id: str, now: float) -> bool:
        t = self.tracks.get(station_id)
        return bool(t and t.last_detection_ts is not None and now - t.last_detection_ts <= self.config.fresh_timeout_s)

    # ------------------------------------------------------------ ingest
    def ingest(self, obs: Observation) -> dict[str, Any] | None:
        """Process one observation. Returns a measurement dict for detections."""
        track = self._track(obs.station_id)
        if obs.kind == ObservationKind.DETECTION and obs.rssi is not None:
            result = track.filter.update(obs.rssi)
            track.last_detection_ts = obs.timestamp
            track.last_raw = obs.rssi
            track.last_mac = obs.mac
            track.detections += 1
            if not result.accepted:
                track.rejected += 1
            track.recent_raw.append(float(obs.rssi))
            track.history.append((obs.timestamp, obs.rssi, result.smoothed))
            if obs.mac:
                self.child_mac = obs.mac
            if obs.child_id:
                self.child_id = obs.child_id
            self.ever_detected = True
            self._recompute_estimate(obs.timestamp)
            st = self.stations.get(obs.station_id)
            dist = estimate_distance(result.smoothed, st.rssi_at_1m, st.path_loss_exponent) if st else None
            return {
                "station_id": obs.station_id,
                "t": obs.timestamp,
                "raw": obs.rssi,
                "smoothed": round(result.smoothed, 2),
                "accepted": result.accepted,
                "distance_m": _r(dist),
                "mac": obs.mac,
            }
        if obs.kind in (ObservationKind.SCAN_STARTED, ObservationKind.HEARTBEAT):
            track.last_scan_ts = obs.timestamp
        elif obs.kind == ObservationKind.NOT_DETECTED:
            track.last_scan_ts = obs.timestamp
            track.not_detected += 1
        elif obs.kind == ObservationKind.BOOT:
            track.last_boot_ts = obs.timestamp
            track.last_scan_ts = obs.timestamp
        return None

    def _sigma(self, track: StationTrack) -> float:
        return max(std_dev(list(track.recent_raw)), self.config.min_rssi_sigma_db)

    def _recompute_estimate(self, now: float) -> None:
        pair = self.pair
        if not pair:
            return
        a_id, b_id = pair
        fresh_all = self.fresh_stations(now)
        if a_id in fresh_all and b_id in fresh_all:
            ta, tb = self.tracks[a_id], self.tracks[b_id]
            sa, sb = self.stations[a_id], self.stations[b_id]
            assert ta.smoothed is not None and tb.smoothed is not None
            d_a = estimate_distance(ta.smoothed, sa.rssi_at_1m, sa.path_loss_exponent)
            d_b = estimate_distance(tb.smoothed, sb.rssi_at_1m, sb.path_loss_exponent)
            rel = relative_position(d_a, d_b)
            sig_a = distance_sigma(d_a, self._sigma(ta), sa.path_loss_exponent)
            sig_b = distance_sigma(d_b, self._sigma(tb), sb.path_loss_exponent)
            sigma_rel = min(max(relative_position_sigma(d_a, d_b, sig_a, sig_b), 0.02), 0.5)
            diff = ta.smoothed - tb.smoothed
            est: dict[str, Any] = {
                "t": now,
                "rel": rel,
                "sigma_rel": sigma_rel,
                "distance_a_m": d_a,
                "distance_b_m": d_b,
                "rssi_diff_db": diff,
                "method": "line",
            }
            pos = self._position_2d(fresh_all) if self.config.enable_2d and len(fresh_all) >= 3 else None
            if pos is not None:
                mpu = self.meters_per_unit
                zone = self.classifier.propose(self._zone_2d(pos.x, pos.y))
                est.update(
                    method="2d",
                    x=pos.x / mpu,
                    y=pos.y / mpu,
                    sigma_xy_m=pos.sigma,
                    residual_m=pos.residual_rms,
                    stations_used=list(fresh_all),
                )
            else:
                zone = self.classifier.update(diff)
            est["zone"] = zone.value
            self.estimate = est
            self.last_known = dict(est)
            self.last_zone = {"t": now, "zone": zone.value}
            self.trail.append({"t": now, "rel": rel, "x": est.get("x"), "y": est.get("y")})
        elif fresh_all:
            best = self._best_fresh(fresh_all)
            zone = self._coverage_zone(best) if best else Zone.UNKNOWN
            self.classifier.force(zone)
            self.estimate = None
            self.last_zone = {"t": now, "zone": zone.value}

    # ---------------------------------------------------------- snapshot
    def status(self, now: float) -> TrackingStatus:
        pair = self.pair or tuple(self.stations)
        if not self.has_receivers:
            return TrackingStatus.NO_RECEIVERS
        if not any(l.operational for l in self.links.values()):
            return TrackingStatus.SYSTEM_FAULT
        fresh = [s for s in pair if self.is_operational(s) and self.is_fresh(s, now)]
        if len(fresh) >= 2:
            return TrackingStatus.TRACKING
        if self.fresh_stations(now):
            return TrackingStatus.PARTIAL
        for s in self.stations:
            t = self.tracks.get(s)
            if self.is_operational(s) and t and t.last_detection_ts is not None and now - t.last_detection_ts <= self.config.lost_timeout_s:
                return TrackingStatus.STALE
        return TrackingStatus.SIGNAL_LOST if self.ever_detected else TrackingStatus.SEARCHING

    def freshness(self, station_id: str, now: float) -> str:
        t = self.tracks.get(station_id)
        if not t or t.last_detection_ts is None:
            return "none"
        age = now - t.last_detection_ts
        if age <= self.config.fresh_timeout_s:
            return "fresh"
        if age <= self.config.lost_timeout_s:
            return "stale"
        return "lost"

    def _point(self, rel: float) -> tuple[float, float] | None:
        pair = self.pair
        if not pair:
            return None
        a, b = self.stations[pair[0]], self.stations[pair[1]]
        return project_on_segment(rel, a.map_x, a.map_y, b.map_x, b.map_y)

    def _estimate_view(self, est: dict[str, Any] | None) -> dict[str, Any] | None:
        if not est:
            return None
        D = self.physical_distance_m
        sigma_rel = est.get("sigma_rel")
        is_2d = est.get("method") == "2d" and est.get("x") is not None
        pt = (est["x"], est["y"]) if is_2d else self._point(est["rel"])
        mpu = self.meters_per_unit
        sigma_xy = est.get("sigma_xy_m") if is_2d else None
        dist_a_2d = None
        if is_2d and self.pair:
            a = self.stations[self.pair[0]]
            dist_a_2d = math.hypot(est["x"] - a.map_x, est["y"] - a.map_y) * mpu
        return {
            "t": est["t"],
            "rel": round(est["rel"], 4),
            "x": _r(pt[0]) if pt else None,
            "y": _r(pt[1]) if pt else None,
            "method": "2d" if is_2d else "line",
            "sigma_xy_m": _r(sigma_xy),
            "sigma_xy_units": _r(sigma_xy / mpu) if sigma_xy is not None else None,
            "distance_from_a_2d_m": _r(dist_a_2d),
            "residual_m": _r(est.get("residual_m")) if is_2d else None,
            "stations_used": est.get("stations_used") if is_2d else None,
            "distance_from_a_m": round(est["rel"] * D, 2),
            "sigma_rel": _r(sigma_rel, 4),
            "sigma_along_m": _r(sigma_rel * D) if sigma_rel is not None else None,
            "distance_a_m": _r(est.get("distance_a_m")),
            "distance_b_m": _r(est.get("distance_b_m")),
            "rssi_diff_db": _r(est.get("rssi_diff_db"), 1),
            "zone": est.get("zone"),
            "coverage_only": bool(est.get("coverage_only")),
        }

    def snapshot(self, now: float) -> dict[str, Any]:
        status = self.status(now)
        pair = self.pair
        in_use = [s for s in self.stations if self.in_use(s)]
        operational_count = sum(1 for s in in_use if self.is_operational(s))
        fresh_all = self.fresh_stations(now)
        estimate = self.estimate if status == TrackingStatus.TRACKING else None
        is_2d = bool(estimate and estimate.get("method") == "2d")
        if status == TrackingStatus.TRACKING and pair:
            # 2-D uses every fresh receiver; the A-B line uses only the pair.
            fresh_ids = list(estimate["stations_used"]) if is_2d and estimate else [s for s in pair if s in fresh_all]
        else:
            fresh_ids = fresh_all
        best = self._best_fresh(fresh_all) if status == TrackingStatus.PARTIAL else None

        if status == TrackingStatus.TRACKING:
            zone = self.classifier.zone
        elif status == TrackingStatus.PARTIAL and best:
            zone = self._coverage_zone(best)
        else:
            zone = Zone.UNKNOWN

        nearest, nearest_certain = None, False
        near_station = {v: k for k, v in ((sid, self._near_zone(sid)) for sid in self.stations) if v != Zone.OVERLAP}
        if pair and status == TrackingStatus.TRACKING:
            ta, tb = self.tracks[pair[0]], self.tracks[pair[1]]
            if zone in near_station:
                nearest, nearest_certain = near_station[zone], True
            elif is_2d and estimate:
                nearest = min(
                    estimate["stations_used"],
                    key=lambda sid: math.hypot(self.stations[sid].map_x - estimate["x"], self.stations[sid].map_y - estimate["y"]),
                )
            elif ta.smoothed is not None and tb.smoothed is not None:
                nearest = pair[0] if ta.smoothed >= tb.smoothed else pair[1]
        elif status == TrackingStatus.PARTIAL and best:
            nearest, nearest_certain = best, True

        stations_view = []
        for sid, st in self.stations.items():
            t = self._track(sid)
            link = self.links.get(sid)
            age = (now - t.last_detection_ts) if t.last_detection_ts is not None else None
            dist = estimate_distance(t.smoothed, st.rssi_at_1m, st.path_loss_exponent) if t.smoothed is not None else None
            stations_view.append(
                {
                    "station_id": sid,
                    "name": st.name,
                    "map_x": st.map_x,
                    "map_y": st.map_y,
                    "link_state": link.state.value if link else LinkState.OFFLINE.value,
                    "link_message": link.message if link else "No serial port assigned",
                    "port": link.port if link else None,
                    "online": bool(link and link.operational),
                    "raw_rssi": t.last_raw,
                    "smoothed_rssi": _r(t.smoothed, 1),
                    "distance_m": _r(dist),
                    "std_db": _r(std_dev(list(t.recent_raw)), 2),
                    "age_s": _r(age, 1),
                    "freshness": self.freshness(sid, now),
                    "last_detection": t.last_detection_ts,
                    "last_scan": t.last_scan_ts,
                    "detections": t.detections,
                    "not_detected": t.not_detected,
                    "rejected_outliers": t.rejected,
                    "rssi_at_1m": st.rssi_at_1m,
                    "path_loss_exponent": st.path_loss_exponent,
                    "calibrated": st.calibrated,
                    "coverage_radius_m": st.coverage_radius_m,
                    "is_pair_member": bool(pair and sid in pair),
                    "in_use": self.in_use(sid),
                    "zone_letter": self.zone_letter(sid),
                }
            )

        if status in DETECTED_STATUSES and pair:
            ages = [now - self.tracks[s].last_detection_ts for s in fresh_ids]  # type: ignore[operator]
            stds = [std_dev(list(self.tracks[s].recent_raw)) for s in fresh_ids]
            counts = [len(self.tracks[s].recent_raw) for s in fresh_ids]
            calibrated = all(self.stations[s].calibrated for s in set(pair) | set(fresh_ids))
            quality, reasons = assess_quality(
                fresh_count=len(fresh_ids),
                operational_count=operational_count,
                ages_s=ages,
                std_devs_db=stds,
                sample_counts=counts,
                calibrated=calibrated,
                fresh_timeout_s=self.config.fresh_timeout_s,
            )
        else:
            quality, reasons = Quality.UNAVAILABLE, [self._unavailable_reason(status)]

        if status == TrackingStatus.TRACKING and not is_2d and len(fresh_all) < 3 and self.can_locate_2d():
            reasons = [*reasons, "Third receiver not fresh: position limited to the A-B line"]

        last_seen = max((t.last_detection_ts for t in self.tracks.values() if t.last_detection_ts), default=None)
        coverage = None
        if status == TrackingStatus.PARTIAL and best:
            sv = next(s for s in stations_view if s["station_id"] == best)
            coverage = {"station_id": best, "distance_m": sv["distance_m"]}

        trail = []
        for p in self.trail:
            pt = (p["x"], p["y"]) if p.get("x") is not None else self._point(p["rel"])
            if pt:
                trail.append({"t": p["t"], "rel": round(p["rel"], 4), "x": round(pt[0], 1), "y": round(pt[1], 1)})

        return {
            "child_id": self.child_id,
            "child_mac": self.child_mac,
            "status": status.value,
            "detected": status in DETECTED_STATUSES,
            "zone": zone.value,
            "nearest_station": nearest,
            "nearest_certain": nearest_certain,
            "quality": quality.value,
            "quality_reasons": reasons,
            "estimate": self._estimate_view(estimate),
            "last_known": self._estimate_view(self.last_known),
            "last_zone": self.last_zone,
            "coverage": coverage,
            "last_seen": last_seen,
            "seconds_since_seen": _r(now - last_seen, 1) if last_seen else None,
            "trail": trail,
            "pair": list(pair) if pair else [],
            "zone_stations": self.zone_stations(),
            "localization": ("2d" if is_2d else "line") if estimate else None,
            "can_locate_2d": self.can_locate_2d(),
            "physical_distance_m": self.physical_distance_m,
            "operational_receivers": operational_count,
            "total_receivers": len(in_use),
            "degraded": self.has_receivers and 0 < operational_count < len(in_use),
            "stations": stations_view,
            "fresh_timeout_s": self.config.fresh_timeout_s,
            "lost_timeout_s": self.config.lost_timeout_s,
        }

    @staticmethod
    def _unavailable_reason(status: TrackingStatus) -> str:
        return {
            TrackingStatus.NO_RECEIVERS: "Monitoring not started: no receiver ports selected",
            TrackingStatus.SYSTEM_FAULT: "All receivers are offline (monitoring system fault)",
            TrackingStatus.SEARCHING: "Beacon not detected yet",
            TrackingStatus.STALE: "Detections are stale",
            TrackingStatus.SIGNAL_LOST: "Signal lost",
        }.get(status, "Unavailable")

    def rssi_history(self, now: float, seconds: float = 120.0) -> list[dict[str, Any]]:
        out = []
        for sid, t in self.tracks.items():
            for ts, raw, sm in t.history:
                if now - ts <= seconds:
                    out.append({"station_id": sid, "t": ts, "raw": raw, "smoothed": round(sm, 2)})
        out.sort(key=lambda m: m["t"])
        return out

    def raw_stats(self, station_id: str) -> dict[str, float | int | None]:
        t = self.tracks.get(station_id)
        if not t:
            return {"samples": 0}
        vals = list(t.recent_raw)
        return {
            "samples": len(vals),
            "std_db": std_dev(vals) if vals else None,
            "mean": (sum(vals) / len(vals)) if vals else None,
        }


def safe_float(value: Any, default: float) -> float:
    try:
        f = float(value)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default
