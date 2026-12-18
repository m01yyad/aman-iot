"""Batched, low-frequency database writes for live data."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from sqlalchemy import delete, select

from ..database import Database
from ..models import AlertEvent, CalibrationRecord, DetectionEvent, MapConfig, RssiMeasurement, Station
from .tracking_engine import StationConfig

log = logging.getLogger("aman.persistence")


class MeasurementWriter:
    """Buffers RSSI measurements and inserts them in batches.

    Stations report roughly one reading per 2.5 s, but buffering keeps the
    database write rate low and independent of future, faster firmware.
    """

    def __init__(self, db: Database) -> None:
        self.db = db
        self._buffer: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def add(self, mode: str, m: dict[str, Any]) -> None:
        with self._lock:
            self._buffer.append(
                {
                    "ts": m["t"],
                    "mode": mode,
                    "station_id": m["station_id"],
                    "device_mac": m.get("mac"),
                    "rssi_raw": m["raw"],
                    "rssi_smoothed": m["smoothed"],
                    "distance_m": m.get("distance_m"),
                    "accepted": m.get("accepted", True),
                }
            )

    def flush(self) -> int:
        with self._lock:
            batch, self._buffer = self._buffer, []
        if not batch:
            return 0
        try:
            with self.db.session() as s:
                s.add_all(RssiMeasurement(**row) for row in batch)
        except Exception:  # noqa: BLE001
            log.exception("Failed to persist %d measurements", len(batch))
            return 0
        return len(batch)


def record_event(db: Database, event: dict[str, Any]) -> dict[str, Any]:
    with db.session() as s:
        row = DetectionEvent(
            ts=event["ts"],
            mode=event["mode"],
            event_type=event["event_type"],
            severity=event.get("severity", "info"),
            station_id=event.get("station_id"),
            device=event.get("device"),
            zone=event.get("zone"),
            rssi=event.get("rssi"),
            message=event["message"],
            details=event.get("details"),
        )
        s.add(row)
        s.flush()
        event = {**event, "id": row.id}
    return event


def load_station_configs(db: Database) -> list[StationConfig]:
    with db.session() as s:
        rows = s.scalars(select(Station).order_by(Station.id)).all()
        return [
            StationConfig(
                station_id=r.id,
                name=r.display_name,
                map_x=r.map_x,
                map_y=r.map_y,
                rssi_at_1m=r.rssi_at_1m,
                path_loss_exponent=r.path_loss_exponent,
                calibrated=r.calibrated,
                coverage_radius_m=r.coverage_radius_m,
            )
            for r in rows
        ]


def load_physical_distance(db: Database) -> float:
    with db.session() as s:
        cfg = s.get(MapConfig, 1)
        return cfg.physical_distance_m if cfg else 4.0


def ensure_station(db: Database, station_id: str, default_x: float = 600.0, default_y: float = 250.0) -> bool:
    """Register a station id first seen in serial output. Returns True if created."""
    with db.session() as s:
        if s.get(Station, station_id) is not None:
            return False
        now = time.time()
        s.add(
            Station(
                id=station_id,
                display_name=station_id.replace("_", " "),
                map_x=default_x,
                map_y=default_y,
                created_at=now,
                updated_at=now,
            )
        )
        return True


def apply_retention(db: Database, retention_days: int) -> dict[str, int]:
    cutoff = time.time() - retention_days * 86400
    with db.session() as s:
        counts = {}
        for model, name in ((RssiMeasurement, "measurements"), (DetectionEvent, "events"), (AlertEvent, "alerts")):
            res = s.execute(delete(model).where(model.ts < cutoff))
            counts[name] = res.rowcount or 0
        res = s.execute(delete(CalibrationRecord).where(CalibrationRecord.created_at < cutoff - 365 * 86400))
    return counts
