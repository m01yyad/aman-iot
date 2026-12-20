"""Pydantic request/response schemas for the REST API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..config import PortSelectionModel

MAC_PATTERN = r"^(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$"


class ModeRequest(BaseModel):
    mode: Literal["hardware", "simulation"]


class PortSelectRequest(BaseModel):
    ports: list[PortSelectionModel] = Field(default_factory=list, max_length=8)


class StationUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=64)
    map_x: float | None = Field(default=None, ge=0, le=1200)
    map_y: float | None = Field(default=None, ge=0, le=760)
    rssi_at_1m: float | None = Field(default=None, ge=-110, le=-10)
    path_loss_exponent: float | None = Field(default=None, ge=1.0, le=6.0)
    coverage_radius_m: float | None = Field(default=None, gt=0, le=100)


class StationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str
    map_x: float
    map_y: float
    rssi_at_1m: float
    path_loss_exponent: float
    calibrated: bool
    calibrated_at: float | None
    coverage_radius_m: float


class StationPosition(BaseModel):
    id: str
    map_x: float = Field(ge=0, le=1200)
    map_y: float = Field(ge=0, le=760)


class MapUpdate(BaseModel):
    physical_distance_m: float | None = Field(default=None, gt=0.1, le=500)
    stations: list[StationPosition] | None = None


class DeviceIn(BaseModel):
    device_name: str = Field(min_length=1, max_length=64)
    mac_address: str | None = Field(default=None, pattern=MAC_PATTERN)
    service_uuid: str | None = Field(default=None, max_length=36)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("mac_address")
    @classmethod
    def _lower(cls, v: str | None) -> str | None:
        return v.lower() if v else v


class DeviceOut(DeviceIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: float


class ChildIn(BaseModel):
    child_code: str = Field(min_length=1, max_length=32)
    display_name: str = Field(min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=0, le=17)
    clothing: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1000)
    ble_device_id: int | None = None


class ChildOut(ChildIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: float
    updated_at: float
    device_name: str | None = None
    active_report_id: int | None = None
    has_face: bool = False


FACE_DESCRIPTOR_LEN = 128


class FaceIn(BaseModel):
    descriptor: list[float] = Field(min_length=FACE_DESCRIPTOR_LEN, max_length=FACE_DESCRIPTOR_LEN)
    samples: int = Field(1, ge=1, le=20)
    consent: bool

    @field_validator("descriptor")
    @classmethod
    def _finite(cls, v: list[float]) -> list[float]:
        import math

        if not all(math.isfinite(x) and abs(x) < 10 for x in v):
            raise ValueError("descriptor values must be finite numbers")
        return v


class CameraSightingIn(BaseModel):
    child_id: int
    camera: Literal["A", "B", "C"]
    distance: float = Field(ge=0, le=2)


class ReportIn(BaseModel):
    child_id: int
    note: str | None = Field(default=None, max_length=1000)
    last_seen_location: str | None = Field(default=None, max_length=120)


class ReportResolve(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class CalibrationStart(BaseModel):
    station_id: str
    distance_m: float = Field(1.0, gt=0, le=50)
    target_samples: int = Field(20, ge=20, le=200)


class CalibrationManual(BaseModel):
    rssi_at_1m: float | None = Field(default=None, ge=-110, le=-10)
    path_loss_exponent: float | None = Field(default=None, ge=1.0, le=6.0)


class SimPosition(BaseModel):
    x: float = Field(ge=-200, le=1400)
    y: float = Field(ge=-200, le=960)


class SimPreset(BaseModel):
    preset: Literal["near_a", "near_b", "middle", "quarter_a", "quarter_b"]


class SimToggle(BaseModel):
    enabled: bool


class SimStation(BaseModel):
    station_id: str
    connected: bool


class SimNoise(BaseModel):
    noise_db: float = Field(ge=0, le=15)


class EvalRunIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    physical_distance_m: float | None = Field(default=None, gt=0.1, le=500)
    near_zone_fraction: float = Field(0.33, gt=0.05, lt=0.5)
    notes: str | None = Field(default=None, max_length=1000)


class EvalCollect(BaseModel):
    true_distance_m: float = Field(ge=0, le=500)
    samples: int = Field(10, ge=1, le=200)


class LatencyStart(BaseModel):
    trial_type: Literal["detection", "signal_loss", "reconnection"]
    station_id: str | None = None


class ClearHistory(BaseModel):
    confirm: str
    mode: Literal["hardware", "simulation", "all"] = "all"
