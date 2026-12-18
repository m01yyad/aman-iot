"""SQLite database setup (SQLAlchemy 2.x)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DEFAULT_CHILD_MAC, DEFAULT_CHILD_NAME, DEFAULT_SERVICE_UUID


class Base(DeclarativeBase):
    pass


class Database:
    """Owns the engine and session factory. Injected into services/routers."""

    def __init__(self, path: Path | str) -> None:
        url = "sqlite://" if str(path) == ":memory:" else f"sqlite:///{Path(path).as_posix()}"
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if str(path) == ":memory:":
            from sqlalchemy.pool import StaticPool

            kwargs["poolclass"] = StaticPool
        self.engine: Engine = create_engine(url, **kwargs)
        event.listen(self.engine, "connect", _sqlite_pragmas)
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False)

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self.SessionLocal()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    def create_all(self) -> None:
        from . import models  # noqa: F401  (register models)

        Base.metadata.create_all(self.engine)
        self.seed()

    def seed(self) -> None:
        """Insert default stations, transmitter, fictional child and map config."""
        from .models import BleDevice, Child, MapConfig, Station

        now = time.time()
        with self.session() as s:
            if s.scalar(select(Station).limit(1)) is None:
                s.add_all(
                    [
                        Station(id="Station_A", display_name="Station A", map_x=330.0, map_y=430.0, created_at=now, updated_at=now),
                        Station(id="Station_B", display_name="Station B", map_x=870.0, map_y=430.0, created_at=now, updated_at=now),
                    ]
                )
            if s.scalar(select(MapConfig).limit(1)) is None:
                s.add(MapConfig(id=1, physical_distance_m=4.0, updated_at=now))
            device = s.scalar(select(BleDevice).where(BleDevice.device_name == DEFAULT_CHILD_NAME))
            if device is None:
                device = BleDevice(
                    device_name=DEFAULT_CHILD_NAME,
                    mac_address=DEFAULT_CHILD_MAC,
                    service_uuid=DEFAULT_SERVICE_UUID,
                    description="ESP32 child transmitter prototype (BLE advertiser)",
                    created_at=now,
                )
                s.add(device)
                s.flush()
            if s.scalar(select(Child).limit(1)) is None:
                s.add(
                    Child(
                        child_code="DEMO-001",
                        display_name="Demo Child (fictional)",
                        age=7,
                        clothing="Green t-shirt, white cap (demonstration profile)",
                        notes="Fictional demonstration profile. Do not enter real personal data.",
                        ble_device_id=device.id,
                        created_at=now,
                        updated_at=now,
                    )
                )


def _sqlite_pragmas(dbapi_conn, _record) -> None:  # pragma: no cover - trivial
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()
