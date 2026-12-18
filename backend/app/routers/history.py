"""Detection history, measurements, alerts, CSV export and data clearing."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import delete, func, select

from ..config import RIYADH_TZ
from ..deps import Container, get_container
from ..models import AlertEvent, DetectionEvent, EvaluationRun, LatencyTrial, MissingReport, RssiMeasurement
from ..schemas import ClearHistory

router = APIRouter(prefix="/api/history", tags=["history"])


def _mode_filter(mode: str):
    return mode if mode in ("hardware", "simulation") else None


def _times(ts: float) -> tuple[str, str]:
    return (
        datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds"),
        datetime.fromtimestamp(ts, tz=RIYADH_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    )


def _event_dict(e: DetectionEvent) -> dict:
    return {"id": e.id, "ts": e.ts, "mode": e.mode, "event_type": e.event_type, "severity": e.severity, "station_id": e.station_id,
            "device": e.device, "zone": e.zone, "rssi": e.rssi, "message": e.message}


@router.get("/events")
def events(
    mode: str = Query("hardware"),
    event_type: str | None = None,
    since: float | None = None,
    until: float | None = None,
    limit: int = Query(200, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    c: Container = Depends(get_container),
) -> dict:
    with c.db.session() as s:
        q = select(DetectionEvent)
        cq = select(func.count(DetectionEvent.id))
        conds = []
        if m := _mode_filter(mode):
            conds.append(DetectionEvent.mode == m)
        if event_type:
            conds.append(DetectionEvent.event_type == event_type)
        if since:
            conds.append(DetectionEvent.ts >= since)
        if until:
            conds.append(DetectionEvent.ts <= until)
        for cond in conds:
            q, cq = q.where(cond), cq.where(cond)
        total = s.scalar(cq) or 0
        rows = s.scalars(q.order_by(DetectionEvent.ts.desc()).offset(offset).limit(limit)).all()
        return {"total": total, "events": [_event_dict(e) for e in rows]}


@router.get("/measurements")
def measurements(
    mode: str = Query("hardware"),
    station_id: str | None = None,
    since: float | None = None,
    limit: int = Query(500, ge=1, le=5000),
    c: Container = Depends(get_container),
) -> dict:
    with c.db.session() as s:
        q = select(RssiMeasurement)
        if m := _mode_filter(mode):
            q = q.where(RssiMeasurement.mode == m)
        if station_id:
            q = q.where(RssiMeasurement.station_id == station_id)
        if since:
            q = q.where(RssiMeasurement.ts >= since)
        rows = s.scalars(q.order_by(RssiMeasurement.ts.desc()).limit(limit)).all()
        return {
            "measurements": [
                {"id": r.id, "ts": r.ts, "mode": r.mode, "station_id": r.station_id, "raw": r.rssi_raw, "smoothed": r.rssi_smoothed,
                 "distance_m": r.distance_m, "accepted": r.accepted}
                for r in rows
            ]
        }


@router.get("/alerts")
def alerts(mode: str = Query("hardware"), limit: int = Query(200, ge=1, le=2000), c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        q = select(AlertEvent)
        if m := _mode_filter(mode):
            q = q.where(AlertEvent.mode == m)
        rows = s.scalars(q.order_by(AlertEvent.ts.desc()).limit(limit)).all()
        return {
            "alerts": [
                {"id": a.id, "ts": a.ts, "mode": a.mode, "report_id": a.report_id, "alert_type": a.alert_type, "severity": a.severity,
                 "station_id": a.station_id, "zone": a.zone, "message": a.message, "acknowledged": a.acknowledged}
                for a in rows
            ]
        }


@router.get("/stats")
def stats(c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        out = {}
        for mode in ("hardware", "simulation"):
            out[mode] = {
                "events": s.scalar(select(func.count(DetectionEvent.id)).where(DetectionEvent.mode == mode)) or 0,
                "measurements": s.scalar(select(func.count(RssiMeasurement.id)).where(RssiMeasurement.mode == mode)) or 0,
                "alerts": s.scalar(select(func.count(AlertEvent.id)).where(AlertEvent.mode == mode)) or 0,
            }
        return out


def _csv_response(rows: list[list], header: list[str], filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/export/events.csv")
def export_events(mode: str = Query("hardware"), c: Container = Depends(get_container)) -> Response:
    with c.db.session() as s:
        q = select(DetectionEvent).order_by(DetectionEvent.ts)
        if m := _mode_filter(mode):
            q = q.where(DetectionEvent.mode == m)
        rows = [[e.id, *_times(e.ts), e.mode, e.event_type, e.severity, e.station_id or "", e.zone or "", e.rssi if e.rssi is not None else "",
                 e.message] for e in s.scalars(q).all()]
    return _csv_response(rows, ["id", "utc", "riyadh_time", "mode", "event_type", "severity", "station_id", "zone", "rssi", "message"],
                         f"aman_events_{mode}.csv")


@router.get("/export/measurements.csv")
def export_measurements(mode: str = Query("hardware"), c: Container = Depends(get_container)) -> Response:
    with c.db.session() as s:
        q = select(RssiMeasurement).order_by(RssiMeasurement.ts)
        if m := _mode_filter(mode):
            q = q.where(RssiMeasurement.mode == m)
        rows = [[r.id, *_times(r.ts), r.mode, r.station_id, r.device_mac or "", r.rssi_raw, r.rssi_smoothed,
                 r.distance_m if r.distance_m is not None else "", int(r.accepted)] for r in s.scalars(q).all()]
    return _csv_response(rows, ["id", "utc", "riyadh_time", "mode", "station_id", "device_mac", "rssi_raw_dbm", "rssi_smoothed_dbm",
                                "estimated_distance_m", "accepted"], f"aman_measurements_{mode}.csv")


@router.post("/clear")
async def clear(req: ClearHistory, c: Container = Depends(get_container)) -> dict:
    if req.confirm != "CLEAR":
        raise HTTPException(400, 'Type "CLEAR" to confirm deleting history.')
    counts = {}
    with c.db.session() as s:
        for model, name in ((RssiMeasurement, "measurements"), (DetectionEvent, "events"), (AlertEvent, "alerts"),
                            (MissingReport, "reports"), (EvaluationRun, "evaluation_runs"), (LatencyTrial, "latency_trials")):
            stmt = delete(model)
            if req.mode != "all":
                stmt = stmt.where(model.mode == req.mode)
            counts[name] = s.execute(stmt).rowcount or 0
    if req.mode in ("all", c.tracking.mode.value):
        c.tracking.activity.clear()
    c.tracking.alerts.refresh()
    await c.tracking.broadcast_state(force=True)
    return {"deleted": counts, "mode": req.mode}
