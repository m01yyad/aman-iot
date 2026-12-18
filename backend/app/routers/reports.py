"""Missing-child report workflow.

Lifecycle: active -> recovered (operator confirms the child was found)
                  -> closed (report closed without recovery, e.g. false alarm).
A BLE detection never changes the report status by itself.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..deps import Container, get_container
from ..models import AlertEvent, Child, DetectionEvent, MissingReport
from ..schemas import ReportIn, ReportResolve

router = APIRouter(prefix="/api/reports", tags=["reports"])


def report_out(r: MissingReport) -> dict:
    ch = r.child
    return {
        "id": r.id,
        "child_id": r.child_id,
        "child_name": ch.display_name if ch else None,
        "child_code": ch.child_code if ch else None,
        "child_age": ch.age if ch else None,
        "child_clothing": ch.clothing if ch else None,
        "device_name": ch.ble_device.device_name if ch and ch.ble_device else None,
        "mode": r.mode,
        "status": r.status,
        "note": r.note,
        "last_seen_location": r.last_seen_location,
        "last_known_zone": r.last_known_zone,
        "last_detected_at": r.last_detected_at,
        "detection_count": r.detection_count,
        "created_at": r.created_at,
        "recovered_at": r.recovered_at,
        "closed_at": r.closed_at,
        "resolution_note": r.resolution_note,
    }


def _load(s, report_id: int) -> MissingReport:
    r = s.scalar(
        select(MissingReport).where(MissingReport.id == report_id).options(selectinload(MissingReport.child).selectinload(Child.ble_device))
    )
    if r is None:
        raise HTTPException(404, "Report not found")
    return r


@router.get("")
def list_reports(status: str | None = Query(None), c: Container = Depends(get_container)) -> list[dict]:
    with c.db.session() as s:
        q = select(MissingReport).options(selectinload(MissingReport.child).selectinload(Child.ble_device)).order_by(MissingReport.created_at.desc())
        if status:
            q = q.where(MissingReport.status == status)
        return [report_out(r) for r in s.scalars(q).all()]


@router.get("/{report_id}")
def get_report(report_id: int, c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        r = _load(s, report_id)
        out = report_out(r)
        end = r.recovered_at or r.closed_at or time.time()
        alerts = s.scalars(select(AlertEvent).where(AlertEvent.report_id == report_id).order_by(AlertEvent.ts.desc())).all()
        events = s.scalars(
            select(DetectionEvent)
            .where(DetectionEvent.mode == r.mode, DetectionEvent.ts >= r.created_at, DetectionEvent.ts <= end,
                   DetectionEvent.event_type.in_(["child_detected", "signal_recovered", "signal_lost", "zone_changed"]))
            .order_by(DetectionEvent.ts.desc())
            .limit(200)
        ).all()
        out["alerts"] = [
            {"id": a.id, "ts": a.ts, "alert_type": a.alert_type, "severity": a.severity, "station_id": a.station_id, "zone": a.zone,
             "message": a.message, "acknowledged": a.acknowledged}
            for a in alerts
        ]
        out["detections"] = [
            {"id": e.id, "ts": e.ts, "event_type": e.event_type, "zone": e.zone, "station_id": e.station_id, "message": e.message} for e in events
        ]
        return out


@router.post("", status_code=201)
async def create_report(req: ReportIn, c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    with c.db.session() as s:
        ch = s.scalar(select(Child).where(Child.id == req.child_id).options(selectinload(Child.ble_device)))
        if ch is None:
            raise HTTPException(404, "Child not found")
        if ch.ble_device is None:
            raise HTTPException(400, "This child has no assigned BLE device, so it cannot be tracked. Assign a device first.")
        existing = s.scalar(select(MissingReport).where(MissingReport.child_id == ch.id, MissingReport.status == "active"))
        if existing:
            raise HTTPException(409, f"An active report (#{existing.id}) already exists for this child")
        r = MissingReport(child_id=ch.id, mode=t.mode.value, status="active", note=req.note,
                          last_seen_location=req.last_seen_location, created_at=time.time())
        s.add(r)
        s.flush()
        r = _load(s, r.id)
        out = report_out(r)
    await t.on_report_changed("report_created", f"Missing report #{out['id']} created for {out['child_name']} (tracking {out['device_name']})",
                              out["id"], "critical")
    return out


async def _resolve(report_id: int, status: str, req: ReportResolve, c: Container) -> dict:
    with c.db.session() as s:
        r = _load(s, report_id)
        if r.status != "active":
            raise HTTPException(409, f"Report is already {r.status}")
        r.status = status
        r.resolution_note = req.note
        if status == "recovered":
            r.recovered_at = time.time()
        r.closed_at = time.time()
        out = report_out(r)
    if status == "recovered":
        await c.tracking.on_report_changed("child_recovered", f"{out['child_name']} confirmed recovered by operator (report #{report_id})",
                                           report_id, "success")
    else:
        await c.tracking.on_report_changed("report_closed", f"Report #{report_id} for {out['child_name']} closed", report_id, "info")
    return out


@router.post("/{report_id}/recover")
async def recover(report_id: int, req: ReportResolve | None = None, c: Container = Depends(get_container)) -> dict:
    return await _resolve(report_id, "recovered", req or ReportResolve(), c)


@router.post("/{report_id}/close")
async def close(report_id: int, req: ReportResolve | None = None, c: Container = Depends(get_container)) -> dict:
    return await _resolve(report_id, "closed", req or ReportResolve(), c)


@router.post("/alerts/{alert_id}/ack")
def acknowledge_alert(alert_id: int, c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        a = s.get(AlertEvent, alert_id)
        if a is None:
            raise HTTPException(404, "Alert not found")
        a.acknowledged = True
        a.acknowledged_at = time.time()
        return {"id": a.id, "acknowledged": True}
