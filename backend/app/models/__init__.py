"""SQLAlchemy ORM models.

Conventions:
* All timestamps are UTC unix epoch seconds (REAL). The UI renders them in
  Asia/Riyadh local time; CSV exports include both UTC ISO and Riyadh time.
* Every row produced by live data carries ``mode`` ('hardware' or
  'simulation') so simulated data is never mixed with real measurements.
"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # firmware STATION_NAME, e.g. Station_A
    display_name: Mapped[str] = mapped_column(String(64))
    map_x: Mapped[float] = mapped_column(Float)
    map_y: Mapped[float] = mapped_column(Float)
    rssi_at_1m: Mapped[float] = mapped_column(Float, default=-59.0)
    path_loss_exponent: Mapped[float] = mapped_column(Float, default=2.5)
    calibrated: Mapped[bool] = mapped_column(Boolean, default=False)
    calibrated_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    coverage_radius_m: Mapped[float] = mapped_column(Float, default=2.0)
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)


class CalibrationRecord(Base):
    __tablename__ = "calibration_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(24))  # reference_1m | path_loss | manual | reset
    distance_m: Mapped[float] = mapped_column(Float, default=1.0)
    median_rssi: Mapped[float | None] = mapped_column(Float, nullable=True)
    mean_rssi: Mapped[float | None] = mapped_column(Float, nullable=True)
    std_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    samples: Mapped[list | None] = mapped_column(JSON, nullable=True)
    result_rssi_at_1m: Mapped[float | None] = mapped_column(Float, nullable=True)
    result_path_loss_exponent: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[float] = mapped_column(Float)


class BleDevice(Base):
    __tablename__ = "ble_devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_name: Mapped[str] = mapped_column(String(64), unique=True)
    mac_address: Mapped[str | None] = mapped_column(String(17), nullable=True)
    service_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[float] = mapped_column(Float)

    children: Mapped[list["Child"]] = relationship(back_populates="ble_device")


class Child(Base):
    __tablename__ = "children"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    child_code: Mapped[str] = mapped_column(String(32), unique=True)
    display_name: Mapped[str] = mapped_column(String(80))
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clothing: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ble_device_id: Mapped[int | None] = mapped_column(ForeignKey("ble_devices.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)

    ble_device: Mapped[BleDevice | None] = relationship(back_populates="children")
    reports: Mapped[list["MissingReport"]] = relationship(back_populates="child", cascade="all, delete-orphan")
    face: Mapped["FaceProfile | None"] = relationship(back_populates="child", cascade="all, delete-orphan", uselist=False)


class FaceProfile(Base):
    """Optional face descriptor for a registered child (camera MVP).

    Stores only the 128-number descriptor computed in the browser, never a
    photo. Created only after guardian consent; deleted with the child.
    """

    __tablename__ = "face_profiles"

    child_id: Mapped[int] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), primary_key=True)
    descriptor: Mapped[list] = mapped_column(JSON)
    samples: Mapped[int] = mapped_column(Integer, default=1)
    consent_at: Mapped[float] = mapped_column(Float)
    created_at: Mapped[float] = mapped_column(Float)

    child: Mapped[Child] = relationship(back_populates="face")


class MissingReport(Base):
    __tablename__ = "missing_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active | recovered | closed
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_seen_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_known_zone: Mapped[str | None] = mapped_column(String(24), nullable=True)
    last_detected_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    detection_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float)
    recovered_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    closed_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    child: Mapped[Child] = relationship(back_populates="reports")
    alerts: Mapped[list["AlertEvent"]] = relationship(back_populates="report", cascade="all, delete-orphan")


class DetectionEvent(Base):
    """Activity log: detections, zone changes, signal loss/recovery, station
    connections, report lifecycle. Drives the activity feed and history."""

    __tablename__ = "detection_events"
    __table_args__ = (Index("ix_detection_events_mode_ts", "mode", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(16))
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="info")  # info | success | warning | critical
    station_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    device: Mapped[str | None] = mapped_column(String(64), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(24), nullable=True)
    rssi: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class RssiMeasurement(Base):
    __tablename__ = "rssi_measurements"
    __table_args__ = (Index("ix_rssi_mode_ts", "mode", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(16))
    station_id: Mapped[str] = mapped_column(String(32), index=True)
    device_mac: Mapped[str | None] = mapped_column(String(17), nullable=True)
    rssi_raw: Mapped[int] = mapped_column(Integer)
    rssi_smoothed: Mapped[float] = mapped_column(Float)
    distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    accepted: Mapped[bool] = mapped_column(Boolean, default=True)


class AlertEvent(Base):
    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[float] = mapped_column(Float, index=True)
    mode: Mapped[str] = mapped_column(String(16))
    report_id: Mapped[int | None] = mapped_column(ForeignKey("missing_reports.id", ondelete="CASCADE"), nullable=True)
    alert_type: Mapped[str] = mapped_column(String(32))  # child_detected | zone_update | signal_lost
    severity: Mapped[str] = mapped_column(String(16), default="critical")
    station_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(24), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    acknowledged_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    report: Mapped[MissingReport | None] = relationship(back_populates="alerts")


class MapConfig(Base):
    __tablename__ = "map_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    physical_distance_m: Mapped[float] = mapped_column(Float, default=4.0)
    layout_name: Mapped[str] = mapped_column(String(64), default="Conceptual courtyard layout")
    updated_at: Mapped[float] = mapped_column(Float)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[float] = mapped_column(Float)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(16))
    physical_distance_m: Mapped[float] = mapped_column(Float)
    near_zone_fraction: Mapped[float] = mapped_column(Float, default=0.33)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    settings_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[float] = mapped_column(Float)

    samples: Mapped[list["EvaluationSample"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class EvaluationSample(Base):
    __tablename__ = "evaluation_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    ts: Mapped[float] = mapped_column(Float)
    true_distance_m: Mapped[float] = mapped_column(Float)  # measured physical ground truth (from Station A)
    true_zone: Mapped[str] = mapped_column(String(24))
    est_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)  # software output
    est_rel: Mapped[float | None] = mapped_column(Float, nullable=True)
    est_zone: Mapped[str | None] = mapped_column(String(24), nullable=True)
    status: Mapped[str] = mapped_column(String(24))
    rssi_a_raw: Mapped[float | None] = mapped_column(Float, nullable=True)
    rssi_b_raw: Mapped[float | None] = mapped_column(Float, nullable=True)
    rssi_a_smoothed: Mapped[float | None] = mapped_column(Float, nullable=True)
    rssi_b_smoothed: Mapped[float | None] = mapped_column(Float, nullable=True)

    run: Mapped[EvaluationRun] = relationship(back_populates="samples")


class LatencyTrial(Base):
    __tablename__ = "latency_trials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(16))
    trial_type: Mapped[str] = mapped_column(String(32))  # detection | signal_loss | reconnection
    station_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[float] = mapped_column(Float)
    completed_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | completed | cancelled | timeout
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
