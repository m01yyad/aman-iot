"""Missing-child alerting.

Rules:
* An alert is raised when the transmitter of a child with an **active**
  missing report is detected: once per *detection episode* (an episode ends
  only when the signal is lost or monitoring stops), so the operator is not
  alerted on every BLE advertisement.
* A new episode that starts within ``cooldown_s`` of the previous alert is
  recorded as a quiet update instead of a prominent alert.
* Detecting a signal never marks a child as recovered: only an operator can.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..database import Database
from ..models import AlertEvent, Child, MissingReport

log = logging.getLogger("aman.alerts")

ZONE_TEXT = {
    "near_a": "near {a}",
    "near_b": "near {b}",
    "overlap": "between {a} and {b} (overlapping coverage)",
    "coverage_a": "within {a} coverage (only {a} detects)",
    "coverage_b": "within {b} coverage (only {b} detects)",
    "near_c": "near {c}",
    "coverage_c": "within {c} coverage (only {c} detects)",
    "unknown": "unknown location",
}
EPISODE_ENDING = {"signal_lost", "no_receivers", "system_fault", "searching"}


def zone_text(zone: str | None, snap: dict[str, Any]) -> str:
    names = {s["station_id"]: s["name"] for s in snap.get("stations", [])}
    pair = snap.get("pair") or ["Station_A", "Station_B"]
    a = names.get(pair[0], pair[0]) if pair else "Station A"
    b = names.get(pair[1], pair[1]) if len(pair) > 1 else "Station B"
    c_id = (snap.get("zone_stations") or {}).get("c")
    c = names.get(c_id, c_id) if c_id else "Station C"
    if zone == "overlap" and snap.get("localization") == "2d":
        return "between the stations (overlapping coverage)"
    return ZONE_TEXT.get(zone or "unknown", "unknown location").format(a=a, b=b, c=c)


@dataclass
class ActiveReport:
    id: int
    child_name: str
    child_code: str
    device_name: str | None
    device_mac: str | None


class AlertManager:
    def __init__(self, db: Database, cooldown_s: float = 120.0) -> None:
        self.db = db
        self.cooldown_s = cooldown_s
        self.mode = "hardware"
        self._reports: list[ActiveReport] = []
        self._episode_alerted: set[int] = set()
        self._last_alert_ts: dict[int, float] = {}
        self._last_report_touch: dict[int, float] = {}

    # ------------------------------------------------------------ cache
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._episode_alerted.clear()
        self._last_alert_ts.clear()
        self.refresh()

    def refresh(self) -> None:
        with self.db.session() as s:
            rows = s.scalars(
                select(MissingReport)
                .where(MissingReport.status == "active", MissingReport.mode == self.mode)
                .options(selectinload(MissingReport.child).selectinload(Child.ble_device))
            ).all()
            self._reports = [
                ActiveReport(
                    id=r.id,
                    child_name=r.child.display_name,
                    child_code=r.child.child_code,
                    device_name=r.child.ble_device.device_name if r.child.ble_device else None,
                    device_mac=(r.child.ble_device.mac_address or "").lower() if r.child.ble_device else None,
                )
                for r in rows
            ]
        active_ids = {r.id for r in self._reports}
        self._episode_alerted &= active_ids

    @property
    def active_reports(self) -> list[ActiveReport]:
        return list(self._reports)

    def _matches(self, report: ActiveReport, snap: dict[str, Any]) -> bool:
        if report.device_name and report.device_name == snap.get("child_id"):
            return True
        mac = (snap.get("child_mac") or "").lower()
        return bool(report.device_mac and mac and report.device_mac == mac)

    # --------------------------------------------------------- evaluate
    def evaluate(self, prev: dict[str, Any] | None, snap: dict[str, Any], now: float | None = None) -> list[dict[str, Any]]:
        """Compare consecutive tracking snapshots and produce alert events."""
        now = now or time.time()
        if not self._reports:
            return []
        out: list[dict[str, Any]] = []
        status = snap["status"]
        prev_status = prev["status"] if prev else None
        for report in self._reports:
            if not self._matches(report, snap):
                continue
            if status in EPISODE_ENDING and report.id in self._episode_alerted:
                self._episode_alerted.discard(report.id)
                if status == "signal_lost":
                    out.append(self._make(report, "signal_lost", "warning", snap, now,
                                          f"{report.child_name}: signal lost. Last known: {zone_text((snap.get('last_zone') or {}).get('zone'), snap)}."))
            if snap["detected"]:
                if report.id not in self._episode_alerted:
                    self._episode_alerted.add(report.id)
                    recent = now - self._last_alert_ts.get(report.id, -1e9) < self.cooldown_s
                    if recent:
                        out.append(self._make(report, "redetected", "info", snap, now,
                                              f"{report.child_name} detected again {zone_text(snap['zone'], snap)}."))
                    else:
                        self._last_alert_ts[report.id] = now
                        out.append(self._make(report, "child_detected", "critical", snap, now,
                                              f"Missing child {report.child_name} ({report.child_code}) detected {zone_text(snap['zone'], snap)}."))
                elif prev and prev.get("zone") != snap["zone"] and prev_status in ("tracking", "partial"):
                    out.append(self._make(report, "zone_update", "info", snap, now,
                                          f"{report.child_name} now {zone_text(snap['zone'], snap)}."))
                self._touch_report(report.id, snap, now, force=bool(out))
        if out:
            self._persist(out)
        return out

    def on_report_created(self, report_id: int, snap: dict[str, Any]) -> list[dict[str, Any]]:
        """Called right after a report is activated: alert at once if the child is already detected."""
        self.refresh()
        self._episode_alerted.discard(report_id)
        report = next((r for r in self._reports if r.id == report_id), None)
        if report is None or not snap.get("detected") or not self._matches(report, snap):
            return []
        return self.evaluate(None, snap)

    # ---------------------------------------------------------- helpers
    def _make(self, report: ActiveReport, alert_type: str, severity: str, snap: dict[str, Any], now: float, message: str) -> dict[str, Any]:
        est = snap.get("estimate") or snap.get("last_known")
        return {
            "ts": now,
            "mode": self.mode,
            "report_id": report.id,
            "child_name": report.child_name,
            "child_code": report.child_code,
            "alert_type": alert_type,
            "severity": severity,
            "station_id": snap.get("nearest_station"),
            "zone": snap.get("zone"),
            "message": message,
            "prominent": severity == "critical",
            "position": {"x": est.get("x"), "y": est.get("y")} if est else None,
        }

    def _persist(self, alerts: list[dict[str, Any]]) -> None:
        try:
            with self.db.session() as s:
                for a in alerts:
                    row = AlertEvent(
                        ts=a["ts"],
                        mode=a["mode"],
                        report_id=a["report_id"],
                        alert_type=a["alert_type"],
                        severity=a["severity"],
                        station_id=a["station_id"],
                        zone=a["zone"],
                        message=a["message"],
                        details={"position": a["position"], "child_code": a["child_code"]},
                    )
                    s.add(row)
                    s.flush()
                    a["id"] = row.id
        except Exception:  # noqa: BLE001
            log.exception("Failed to persist alerts")

    def _touch_report(self, report_id: int, snap: dict[str, Any], now: float, force: bool) -> None:
        """Update report last-seen info (throttled to avoid frequent writes)."""
        if not force and now - self._last_report_touch.get(report_id, 0) < 15:
            return
        self._last_report_touch[report_id] = now
        try:
            with self.db.session() as s:
                r = s.get(MissingReport, report_id)
                if r is None or r.status != "active":
                    return
                r.last_known_zone = snap.get("zone")
                r.last_seen_location = zone_text(snap.get("zone"), snap)[:120]
                r.last_detected_at = snap.get("last_seen") or now
                if force:  # count alert-worthy detections, not periodic refreshes
                    r.detection_count = (r.detection_count or 0) + 1
        except Exception:  # noqa: BLE001
            log.exception("Failed to update report %s", report_id)
