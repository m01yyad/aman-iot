"""Application configuration.

Two layers:

* :class:`AppConfig` - process-level settings from environment variables
  (host, port, database path). Read once at startup. See ``.env.example``.
* :class:`RuntimeSettings` - operator-tunable settings (signal processing,
  timeouts, selected ports...). Persisted in SQLite and editable from the
  dashboard Settings page.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
APP_VERSION = "1.0.0"

# Saudi Arabia does not observe daylight saving time: Asia/Riyadh is always UTC+3.
# A fixed offset avoids depending on the tzdata package on Windows.
RIYADH_TZ = timezone(timedelta(hours=3), name="Asia/Riyadh")

DEFAULT_CHILD_NAME = "AMAN_CHILD_001"
DEFAULT_CHILD_MAC = "d4:e9:f4:b4:d8:96"
DEFAULT_SERVICE_UUID = "12345678-1234-1234-1234-123456789abc"

# Version 2: stability defaults (median 5, EMA 0.2, MAD outlier rejection).
SETTINGS_VERSION = 2
# Keys whose stored value is replaced by the new default when upgrading from an older version.
SETTINGS_UPGRADE_RESET = {2: ("ema_alpha", "median_window", "outlier_db")}


def _project_path(value: str) -> Path:
    """Relative paths in .env are relative to the project folder, not the current directory."""
    p = Path(value)
    return p if p.is_absolute() else PROJECT_DIR / p


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines); avoids an extra dependency."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class AppConfig:
    host: str = "127.0.0.1"
    port: int = 8000
    db_path: Path = field(default_factory=lambda: BACKEND_DIR / "data" / "aman.db")
    frontend_dist: Path = field(default_factory=lambda: PROJECT_DIR / "frontend" / "dist")
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "AppConfig":
        _load_dotenv(PROJECT_DIR / ".env")
        db = os.environ.get("AMAN_DB_PATH")
        dist = os.environ.get("AMAN_FRONTEND_DIST")
        return cls(
            host=os.environ.get("AMAN_HOST", "127.0.0.1"),
            port=int(os.environ.get("AMAN_PORT", "8000")),
            db_path=_project_path(db) if db else BACKEND_DIR / "data" / "aman.db",
            frontend_dist=_project_path(dist) if dist else PROJECT_DIR / "frontend" / "dist",
            log_level=os.environ.get("AMAN_LOG_LEVEL", "INFO").upper(),
        )


class PortSelectionModel(BaseModel):
    port: str = Field(min_length=1, max_length=64)
    expected_station: str | None = Field(default=None, max_length=32)


class RuntimeSettings(BaseModel):
    """Operator-tunable settings (persisted)."""

    # Bumped when defaults change in a way that must override stored values (see SettingsStore).
    settings_version: int = SETTINGS_VERSION

    operating_mode: Literal["hardware", "simulation"] = "hardware"

    # Signal processing (per station): MAD spike rejection -> rolling median -> EMA
    ema_alpha: float = Field(0.2, gt=0.0, le=1.0)
    median_window: int = Field(5, ge=1, le=15)
    outlier_db: float = Field(8.0, ge=0.0, le=60.0)  # minimum deviation before a sample can be a spike
    outlier_mad_k: float = Field(3.0, ge=0.0, le=10.0)  # 0 = outlier rejection off

    # Nearest-station hysteresis
    switch_margin_db: float = Field(8.0, ge=0.0, le=40.0)
    switch_confirm_cycles: int = Field(3, ge=1, le=20)

    # Marker smoothing and stationary detection
    position_alpha: float = Field(0.35, gt=0.0, le=1.0)
    position_deadband_m: float = Field(0.25, ge=0.0, le=5.0)
    max_speed_mps: float = Field(2.0, ge=0.0, le=20.0)  # 0 = no speed limit
    stationary_spread_m: float = Field(0.5, ge=0.0, le=5.0)
    stationary_rssi_db: float = Field(3.0, ge=0.0, le=20.0)
    stationary_window_s: float = Field(3.0, ge=1.0, le=30.0)

    # Freshness / signal loss
    fresh_timeout_s: float = Field(5.0, ge=1.0, le=120.0)
    lost_timeout_s: float = Field(10.0, ge=2.0, le=600.0)
    station_silence_timeout_s: float = Field(8.0, ge=3.0, le=120.0)

    # Zone classification
    zone_threshold_db: float = Field(6.0, ge=1.0, le=30.0)
    zone_hysteresis_db: float = Field(2.0, ge=0.0, le=10.0)
    zone_confirm_count: int = Field(3, ge=1, le=10)
    trail_length: int = Field(40, ge=0, le=500)

    # Serial
    baud_rate: int = Field(115200, ge=1200, le=2_000_000)
    identify_on_connect: bool = True
    auto_connect_saved_ports: bool = True
    selected_ports: list[PortSelectionModel] = Field(default_factory=list)
    target_mac: str | None = Field(default=None, description="Optional: only accept this transmitter MAC")

    # Laptop Bluetooth as an extra receiver (Station C) and 2-D localization
    laptop_scanner_enabled: bool = False
    laptop_scan_window_s: float = Field(2.5, ge=1.0, le=10.0)
    child_ble_name: str = Field("AMAN_CHILD_001", min_length=1, max_length=40)
    enable_2d: bool = True

    # Alerts & data
    alert_cooldown_s: float = Field(120.0, ge=0.0, le=3600.0)
    retention_days: int = Field(30, ge=1, le=3650)
    persist_measurements: bool = True

    # Camera (supplementary)
    camera_zone: str = Field("Station A - Gate 1", max_length=80)

    @model_validator(mode="after")
    def _check_timeouts(self) -> "RuntimeSettings":
        if self.lost_timeout_s <= self.fresh_timeout_s:
            raise ValueError("lost_timeout_s must be greater than fresh_timeout_s")
        if self.zone_hysteresis_db >= self.zone_threshold_db:
            raise ValueError("zone_hysteresis_db must be smaller than zone_threshold_db")
        if self.target_mac:
            self.target_mac = self.target_mac.strip().lower() or None
        return self
