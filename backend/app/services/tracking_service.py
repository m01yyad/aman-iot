"""Tracking service: the application's orchestration layer.

Data flow::

    StationDataSource (serial threads | simulation tasks)
        --submit(Observation)-->  asyncio.Queue
        --> TrackingEngine.ingest()      (signal processing, localization)
        --> detect_transitions()         (activity events)
        --> AlertManager.evaluate()      (missing-child alerts)
        --> CalibrationService / EvaluationService
        --> MeasurementWriter (batched SQLite) + Broadcaster (WebSocket)

Exactly one data source is active at a time. Switching mode stops the old
source (releasing COM ports), resets all in-memory tracking state and tags
all new rows with the new mode, so simulated and real data never mix.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import asdict
from typing import Any, Callable

from sqlalchemy import select

from ..config import RuntimeSettings
from ..database import Database
from ..models import DetectionEvent
from ..websocket.manager import Broadcaster
from .alert_manager import AlertManager, zone_text
from .ble_scanner import LAPTOP_STATION_ID, LaptopBleScanner
from .calibration import CalibrationService
from .evaluation import EvaluationService
from .observations import DataMode, Observation, StationDataSource
from .persistence import (
    MeasurementWriter,
    apply_retention,
    ensure_station,
    load_physical_distance,
    load_station_configs,
    record_event,
)
from .serial_manager import PortSelection, SerialFactory, SerialManager, open_pyserial
from .settings_store import SettingsStore
from .simulation import SimGeometry, SimulationDataSource
from .tracking_engine import DETECTED_STATUSES, TrackingConfig, TrackingEngine, TrackingStatus

log = logging.getLogger("aman.tracking")

DETECTED = {s.value for s in DETECTED_STATUSES}


def tracking_config(s: RuntimeSettings) -> TrackingConfig:
    return TrackingConfig(
        ema_alpha=s.ema_alpha,
        median_window=s.median_window,
        outlier_db=s.outlier_db,
        outlier_mad_k=s.outlier_mad_k,
        switch_margin_db=s.switch_margin_db,
        switch_confirm_cycles=s.switch_confirm_cycles,
        position_alpha=s.position_alpha,
        position_deadband_m=s.position_deadband_m,
        max_speed_mps=s.max_speed_mps,
        stationary_spread_m=s.stationary_spread_m,
        stationary_rssi_db=s.stationary_rssi_db,
        stationary_window_s=s.stationary_window_s,
        fresh_timeout_s=s.fresh_timeout_s,
        lost_timeout_s=s.lost_timeout_s,
        zone_threshold_db=s.zone_threshold_db,
        zone_hysteresis_db=s.zone_hysteresis_db,
        zone_confirm_count=s.zone_confirm_count,
        trail_length=s.trail_length,
        enable_2d=s.enable_2d,
    )


def detect_transitions(prev: dict[str, Any] | None, snap: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive activity events from two consecutive tracking snapshots (pure)."""
    if prev is None:
        return []
    events: list[dict[str, Any]] = []
    prev_st = {s["station_id"]: s for s in prev["stations"]}
    for st in snap["stations"]:
        p = prev_st.get(st["station_id"])
        if p is None or p["online"] == st["online"]:
            continue
        if st["online"]:
            events.append({"event_type": "station_connected", "severity": "success", "station_id": st["station_id"],
                           "message": f"{st['name']} connected" + (f" on {st['port']}" if st.get("port") else "")})
        else:
            reason = st.get("link_message") or st["link_state"]
            events.append({"event_type": "station_disconnected", "severity": "warning", "station_id": st["station_id"],
                           "message": f"{st['name']} disconnected ({reason})"})

    ps, ns = prev["status"], snap["status"]
    zone = snap.get("zone")
    if ns != ps:
        if ns in DETECTED and ps not in DETECTED and ps != TrackingStatus.STALE.value:
            if ps == TrackingStatus.SIGNAL_LOST.value:
                gap = snap["last_seen"] - prev["last_seen"] if prev.get("last_seen") and snap.get("last_seen") else None
                msg = "Signal recovered" + (f" after {gap:.0f} s" if gap else "") + f": {zone_text(zone, snap)}"
                events.append({"event_type": "signal_recovered", "severity": "success", "zone": zone,
                               "station_id": snap.get("nearest_station"), "message": msg})
            else:
                events.append({"event_type": "child_detected", "severity": "success", "zone": zone,
                               "station_id": snap.get("nearest_station"),
                               "message": f"{snap['child_id']} detected: {zone_text(zone, snap)}"})
        elif ns == TrackingStatus.SIGNAL_LOST.value:
            last_zone = (snap.get("last_zone") or {}).get("zone")
            events.append({"event_type": "signal_lost", "severity": "warning", "zone": last_zone,
                           "message": f"Signal lost: no detection for more than {snap['lost_timeout_s']:.0f} s while receivers are operational. "
                                      f"Last known: {zone_text(last_zone, snap)}"})
        elif ns == TrackingStatus.SYSTEM_FAULT.value:
            events.append({"event_type": "system_fault", "severity": "critical",
                           "message": "All receivers are offline: monitoring system fault (this does not mean the child is missing)"})
        if ps == TrackingStatus.SYSTEM_FAULT.value and ns not in (TrackingStatus.NO_RECEIVERS.value, TrackingStatus.SYSTEM_FAULT.value):
            events.append({"event_type": "system_restored", "severity": "success", "message": "Monitoring restored: at least one receiver is operational"})
    elif ns in DETECTED and zone != prev.get("zone"):
        events.append({"event_type": "zone_changed", "severity": "info", "zone": zone, "station_id": snap.get("nearest_station"),
                       "message": f"Zone changed: {zone_text(prev.get('zone'), snap)} → {zone_text(zone, snap)}"})
    return events


class TrackingService:
    BROADCAST_MIN_INTERVAL_S = 0.25

    def __init__(
        self,
        db: Database,
        settings: SettingsStore,
        broadcaster: Broadcaster,
        *,
        serial_factory: SerialFactory = open_pyserial,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db = db
        self.settings_store = settings
        self.broadcaster = broadcaster
        self.clock = clock
        s = settings.get()
        self.mode = DataMode(s.operating_mode)
        self.serial = SerialManager(
            baud=s.baud_rate,
            serial_factory=serial_factory,
            identify_on_connect=s.identify_on_connect,
            silence_timeout_s=s.station_silence_timeout_s,
            target_mac=s.target_mac,
        )
        self.simulation = SimulationDataSource(self._sim_geometry)
        self.ble = LaptopBleScanner(window_s=s.laptop_scan_window_s, child_name=s.child_ble_name, target_mac=s.target_mac)
        # Third receiver position for 2-D localization (off the A-B line; drag it on the map to match reality).
        ensure_station(db, LAPTOP_STATION_ID, default_x=600.0, default_y=205.0)
        self.engine = self._new_engine()
        self.alerts = AlertManager(db, s.alert_cooldown_s)
        self.calibration = CalibrationService()
        self.evaluation = EvaluationService(db)
        self.writer = MeasurementWriter(db)
        self.activity: deque[dict[str, Any]] = deque(maxlen=150)
        self.source: StationDataSource = self.serial
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[Observation] | None = None
        self._refresh_event: asyncio.Event | None = None
        self._process_lock: asyncio.Lock | None = None
        self._tasks: list[asyncio.Task] = []
        self._prev_snapshot: dict[str, Any] | None = None
        self._last_broadcast = 0.0
        self.started_at = clock()
        self.dropped_cross_mode = 0

    # ------------------------------------------------------------ setup
    def _new_engine(self) -> TrackingEngine:
        return TrackingEngine(
            tracking_config(self.settings_store.get()),
            load_station_configs(self.db),
            load_physical_distance(self.db),
        )

    def _sim_geometry(self) -> SimGeometry:
        e = self.engine
        return SimGeometry({sid: (s.map_x, s.map_y) for sid, s in e.stations.items()}, e.pair, e.physical_distance_m)

    @property
    def settings(self) -> RuntimeSettings:
        return self.settings_store.get()

    def saved_selection(self) -> list[PortSelection]:
        return [PortSelection(p.port, p.expected_station) for p in self.settings.selected_ports]

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=20000)
        self._refresh_event = asyncio.Event()
        self._process_lock = asyncio.Lock()
        self.serial.on_change = self._request_refresh_threadsafe
        self.ble.on_change = self._request_refresh_threadsafe
        if self.settings.auto_connect_saved_ports and self.settings.selected_ports:
            self.serial.set_pending_selection(self.saved_selection())
        self.alerts.set_mode(self.mode.value)
        self._load_recent_activity()
        self._start_source()
        self.sync_laptop_scanner()
        self._tasks = [
            asyncio.create_task(self._consume(), name="aman-consume"),
            asyncio.create_task(self._ticker(), name="aman-ticker"),
            asyncio.create_task(self._flusher(), name="aman-flush"),
            asyncio.create_task(self._maintenance(), name="aman-maintenance"),
        ]
        log.info("Tracking service started in %s mode", self.mode.value)

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._tasks.clear()
        await asyncio.to_thread(self.source.stop)  # releases serial ports
        await asyncio.to_thread(self.ble.stop)
        self.writer.flush()
        log.info("Tracking service stopped; serial ports released")

    def _start_source(self) -> None:
        self.source = self.serial if self.mode == DataMode.HARDWARE else self.simulation
        self.source.start(self)

    def sync_laptop_scanner(self) -> None:
        """Run the laptop Bluetooth receiver only in hardware mode and only when enabled."""
        want = self.mode == DataMode.HARDWARE and self.settings.laptop_scanner_enabled
        if want and not self.ble.running:
            self.ble.start(self)
        elif not want and self.ble.running:
            self.ble.stop()

    def _request_refresh_threadsafe(self) -> None:
        loop, ev = self._loop, self._refresh_event
        if loop is not None and ev is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass

    # -------------------------------------------- ObservationSink protocol
    def submit(self, observation: Observation) -> None:
        """Thread-safe entry point for data sources."""
        loop, q = self._loop, self._queue
        if loop is None or q is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._enqueue, observation)
        except RuntimeError:
            pass

    def _enqueue(self, obs: Observation) -> None:
        assert self._queue is not None
        try:
            self._queue.put_nowait(obs)
        except asyncio.QueueFull:
            log.warning("Observation queue full; dropping %s", obs.kind)

    # ------------------------------------------------------------- loops
    async def _consume(self) -> None:
        assert self._queue is not None
        while True:
            obs = await self._queue.get()
            try:
                await self.handle_observation(obs)
            except Exception:  # noqa: BLE001
                log.exception("Failed to handle observation %s", obs)

    async def _ticker(self) -> None:
        assert self._refresh_event is not None
        while True:
            try:
                await asyncio.wait_for(self._refresh_event.wait(), timeout=1.0)
            except TimeoutError:
                pass
            self._refresh_event.clear()
            try:
                snap = await self.process_snapshot()
                await self.broadcast_state(snap, force=True)
            except Exception:  # noqa: BLE001
                log.exception("Tick failed")

    async def _flusher(self) -> None:
        while True:
            await asyncio.sleep(3.0)
            await asyncio.to_thread(self.writer.flush)

    async def _maintenance(self) -> None:
        while True:
            try:
                counts = await asyncio.to_thread(apply_retention, self.db, self.settings.retention_days)
                if any(counts.values()):
                    log.info("Retention cleanup removed %s", counts)
            except Exception:  # noqa: BLE001
                log.exception("Retention cleanup failed")
            await asyncio.sleep(6 * 3600)

    # ---------------------------------------------------------- handling
    def refresh_links(self) -> None:
        links = dict(self.source.link_statuses())
        has_receivers = self.source.has_receivers
        if self.mode == DataMode.HARDWARE and self.ble.running:
            links.update(self.ble.link_statuses())
            has_receivers = True
        self.engine.update_links(links, has_receivers)

    def snapshot(self, now: float | None = None) -> dict[str, Any]:
        self.refresh_links()
        snap = self.engine.snapshot(now if now is not None else self.clock())
        snap["mode"] = self.mode.value
        return snap

    async def handle_observation(self, obs: Observation) -> None:
        if obs.mode != self.mode:
            self.dropped_cross_mode += 1  # never mix simulated and hardware data
            return
        if obs.station_id not in self.engine.stations:
            await asyncio.to_thread(ensure_station, self.db, obs.station_id)
            for cfg in load_station_configs(self.db):
                if cfg.station_id not in self.engine.stations:
                    self.engine.upsert_station(cfg)
        self.refresh_links()
        measurement = self.engine.ingest(obs)
        if self.calibration.ingest(obs):
            await self.broadcaster.broadcast({"type": "calibration", "calibration": self.calibration_status()})
        if measurement is None:
            return
        if self.settings.persist_measurements:
            self.writer.add(self.mode.value, measurement)
        await self.broadcaster.broadcast({"type": "measurement", "mode": self.mode.value, "measurement": measurement})
        snap = await self.process_snapshot()
        if self.evaluation.collection is not None:
            await asyncio.to_thread(self.evaluation.on_detection, {**snap, "_mode": self.mode.value})
            await self.broadcaster.broadcast({"type": "evaluation", "collection": self.evaluation.collection_status()})
        await self.broadcast_state(snap)

    async def process_snapshot(self) -> dict[str, Any]:
        """Compute a snapshot, log transitions and evaluate alerts (serialized)."""
        assert self._process_lock is not None
        async with self._process_lock:
            snap = self.snapshot()
            prev, self._prev_snapshot = self._prev_snapshot, snap
            for ev in detect_transitions(prev, snap):
                await self.log_event(**ev)
            alerts = await asyncio.to_thread(self.alerts.evaluate, prev, snap)
            for a in alerts:
                await self.broadcaster.broadcast({"type": "alert", "alert": a})
            result = await asyncio.to_thread(self.evaluation.check_trial, snap, self.clock())
            if result:
                await self.broadcaster.broadcast({"type": "evaluation", "trial": result})
            return snap

    async def log_event(self, event_type: str, message: str, severity: str = "info", station_id: str | None = None,
                        zone: str | None = None, rssi: float | None = None, details: dict | None = None) -> dict[str, Any]:
        event = {
            "ts": self.clock(),
            "mode": self.mode.value,
            "event_type": event_type,
            "severity": severity,
            "station_id": station_id,
            "device": self.engine.child_id,
            "zone": zone,
            "rssi": rssi,
            "message": message,
            "details": details,
        }
        try:
            event = await asyncio.to_thread(record_event, self.db, event)
        except Exception:  # noqa: BLE001
            log.exception("Failed to record event")
        self.activity.appendleft(event)
        await self.broadcaster.broadcast({"type": "activity", "event": event})
        return event

    def _load_recent_activity(self) -> None:
        self.activity.clear()
        with self.db.session() as s:
            rows = s.scalars(
                select(DetectionEvent).where(DetectionEvent.mode == self.mode.value).order_by(DetectionEvent.ts.desc()).limit(50)
            ).all()
            for r in rows:
                self.activity.append(
                    {"id": r.id, "ts": r.ts, "mode": r.mode, "event_type": r.event_type, "severity": r.severity, "station_id": r.station_id,
                     "device": r.device, "zone": r.zone, "rssi": r.rssi, "message": r.message, "details": r.details}
                )

    # --------------------------------------------------------- broadcast
    def calibration_status(self) -> dict | None:
        s = self.calibration.session
        if not s:
            return None
        st = self.engine.stations.get(s.station_id)
        return self.calibration.status(
            now=self.clock(),
            station_online=self.engine.is_operational(s.station_id),
            current_rssi_at_1m=st.rssi_at_1m if st else None,
        )

    def state_message(self, snap: dict[str, Any] | None = None) -> dict[str, Any]:
        snap = snap or self.snapshot()
        return {
            "type": "state",
            "mode": self.mode.value,
            "server_time": self.clock(),
            "tracking": snap,
            "receivers": {
                "has_receivers": self.source.has_receivers or (self.mode == DataMode.HARDWARE and self.ble.running),
                "ports": self.serial.diagnostics() if self.mode == DataMode.HARDWARE else [],
                "laptop_scanner": self.ble.status() if self.mode == DataMode.HARDWARE else None,
            },
            "active_reports": [asdict(r) for r in self.alerts.active_reports],
            "calibration": self.calibration_status(),
            "evaluation": {"collection": self.evaluation.collection_status(), "trial": self.evaluation.trial},
            "simulation": self.simulation.state() if self.mode == DataMode.SIMULATION else None,
        }

    async def broadcast_state(self, snap: dict[str, Any] | None = None, force: bool = False) -> None:
        now = self.clock()
        if not force and now - self._last_broadcast < self.BROADCAST_MIN_INTERVAL_S:
            return
        self._last_broadcast = now
        await self.broadcaster.broadcast(self.state_message(snap))

    # ----------------------------------------------------------- control
    async def set_mode(self, mode: DataMode) -> None:
        if mode == self.mode:
            return
        old = self.mode
        await asyncio.to_thread(self.source.stop)
        await asyncio.to_thread(self.ble.stop)
        if self._queue is not None:
            while not self._queue.empty():
                self._queue.get_nowait()
        await asyncio.to_thread(self.writer.flush)
        self.mode = mode
        self.settings_store.update({"operating_mode": mode.value})
        self.engine = self._new_engine()
        self._prev_snapshot = None
        self.calibration.clear()
        self.evaluation.cancel_collection()
        self.evaluation.cancel_trial()
        self.alerts.set_mode(mode.value)
        self._load_recent_activity()
        if mode == DataMode.HARDWARE:
            self.serial.set_pending_selection(self.saved_selection())
        self._start_source()
        self.sync_laptop_scanner()
        await self.log_event("mode_changed", f"Switched from {old.value} mode to {mode.value} mode", "info")
        await self.broadcast_state(force=True)

    async def select_ports(self, selections: list[PortSelection]) -> None:
        SerialManager.validate_selection(selections)
        self.settings_store.update(
            {"selected_ports": [{"port": s.port, "expected_station": s.expected_station} for s in selections]}
        )
        if self.mode == DataMode.HARDWARE:
            await asyncio.to_thread(self.serial.select, selections)
        await self.broadcast_state(force=True)

    def apply_settings(self, new: RuntimeSettings, old: RuntimeSettings) -> None:
        self.engine.update_config(tracking_config(new))
        self.alerts.cooldown_s = new.alert_cooldown_s
        self.serial.identify_on_connect = new.identify_on_connect
        self.serial.silence_timeout_s = new.station_silence_timeout_s
        self.serial.target_mac = new.target_mac
        self.ble.target_mac = new.target_mac
        self.ble.child_name = new.child_ble_name
        self.ble.window_s = new.laptop_scan_window_s
        if new.laptop_scanner_enabled != old.laptop_scanner_enabled:
            self.sync_laptop_scanner()
        if new.baud_rate != old.baud_rate:
            self.serial.baud = new.baud_rate
            for sel in self.serial.selections():
                w = self.serial.worker(sel.port)
                if w:
                    w.baud = new.baud_rate
                    w.request_reconnect()

    def reload_stations(self) -> None:
        for cfg in load_station_configs(self.db):
            self.engine.upsert_station(cfg)
        self.engine.set_physical_distance(load_physical_distance(self.db))

    async def on_report_changed(self, event_type: str, message: str, report_id: int | None = None, severity: str = "info") -> None:
        await asyncio.to_thread(self.alerts.refresh)
        await self.log_event(event_type, message, severity, details={"report_id": report_id} if report_id else None)
        if event_type == "report_created" and report_id is not None:
            snap = self.snapshot()
            alerts = await asyncio.to_thread(self.alerts.on_report_created, report_id, snap)
            for a in alerts:
                await self.broadcaster.broadcast({"type": "alert", "alert": a})
        await self.broadcast_state(force=True)
