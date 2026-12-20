"""Stations, map configuration and calibration."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from ..deps import Container, get_container
from ..models import CalibrationRecord, MapConfig, Station
from ..services.calibration import MIN_SAMPLES
from ..schemas import CalibrationManual, CalibrationStart, MapUpdate, StationOut, StationUpdate

router = APIRouter(prefix="/api", tags=["stations"])


def _station_out(s: Station) -> dict:
    return StationOut.model_validate(s).model_dump()


@router.get("/stations")
def list_stations(c: Container = Depends(get_container)) -> list[dict]:
    with c.db.session() as s:
        return [_station_out(x) for x in s.scalars(select(Station).order_by(Station.id)).all()]


@router.put("/stations/{station_id}")
async def update_station(station_id: str, req: StationUpdate, c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        st = s.get(Station, station_id)
        if st is None:
            raise HTTPException(404, "Station not found")
        data = req.model_dump(exclude_none=True)
        calibration_changed = "rssi_at_1m" in data or "path_loss_exponent" in data
        for k, v in data.items():
            setattr(st, k, v)
        st.updated_at = time.time()
        if calibration_changed:
            s.add(CalibrationRecord(station_id=station_id, mode=c.tracking.mode.value, kind="manual",
                                    result_rssi_at_1m=st.rssi_at_1m, result_path_loss_exponent=st.path_loss_exponent,
                                    created_at=time.time()))
            st.calibrated = True
            st.calibrated_at = time.time()
        out = _station_out(st)
    c.tracking.reload_stations()
    await c.tracking.broadcast_state(force=True)
    return out


@router.get("/map")
def get_map(c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        cfg = s.get(MapConfig, 1)
        stations = [_station_out(x) for x in s.scalars(select(Station).order_by(Station.id)).all()]
        return {
            "physical_distance_m": cfg.physical_distance_m if cfg else 4.0,
            "layout_name": cfg.layout_name if cfg else "Conceptual courtyard layout",
            "width": 1200,
            "height": 760,
            "stations": stations,
        }


@router.put("/map")
async def update_map(req: MapUpdate, c: Container = Depends(get_container)) -> dict:
    now = time.time()
    with c.db.session() as s:
        cfg = s.get(MapConfig, 1)
        if cfg is None:
            cfg = MapConfig(id=1, physical_distance_m=4.0, updated_at=now)
            s.add(cfg)
        if req.physical_distance_m is not None:
            cfg.physical_distance_m = req.physical_distance_m
        cfg.updated_at = now
        for pos in req.stations or []:
            st = s.get(Station, pos.id)
            if st is None:
                raise HTTPException(404, f"Station {pos.id} not found")
            st.map_x, st.map_y, st.updated_at = pos.map_x, pos.map_y, now
    c.tracking.reload_stations()
    await c.tracking.broadcast_state(force=True)
    return get_map(c)


# ----------------------------------------------------------------- calibration
@router.get("/calibration")
def calibration_status(c: Container = Depends(get_container)) -> dict:
    return {"session": c.tracking.calibration_status()}


@router.post("/calibration/start")
async def calibration_start(req: CalibrationStart, c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    if req.station_id not in t.engine.stations:
        raise HTTPException(404, "Unknown station")
    if abs(req.distance_m - 1.0) > 1e-6 and req.distance_m <= 1.0:
        raise HTTPException(400, "For the path-loss step use a distance greater than 1 m (e.g. 3 m).")
    try:
        t.calibration.start(req.station_id, t.mode.value, req.distance_m, req.target_samples)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    status = t.calibration_status()
    await t.broadcaster.broadcast({"type": "calibration", "calibration": status})
    return {"session": status}


@router.post("/calibration/cancel")
async def calibration_cancel(c: Container = Depends(get_container)) -> dict:
    c.tracking.calibration.cancel()
    status = c.tracking.calibration_status()
    await c.tracking.broadcaster.broadcast({"type": "calibration", "calibration": status})
    return {"session": status}


@router.post("/calibration/discard")
async def calibration_discard(c: Container = Depends(get_container)) -> dict:
    c.tracking.calibration.clear()
    await c.tracking.broadcaster.broadcast({"type": "calibration", "calibration": None})
    return {"session": None}


@router.post("/calibration/apply")
async def calibration_apply(c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    status = t.calibration_status()
    if not status:
        raise HTTPException(400, "No calibration session")
    if status["count"] < MIN_SAMPLES:
        raise HTTPException(400, f"Insufficient samples: at least {MIN_SAMPLES} valid RSSI samples are required.")
    proposed = status.get("proposed")
    if not proposed:
        raise HTTPException(400, "No result could be computed from the collected samples.")
    session = t.calibration.session
    assert session is not None
    now = time.time()
    with c.db.session() as s:
        st = s.get(Station, session.station_id)
        if st is None:
            raise HTTPException(404, "Station not found")
        if "rssi_at_1m" in proposed:
            st.rssi_at_1m = round(float(proposed["rssi_at_1m"]), 1)
        if "path_loss_exponent" in proposed:
            n = float(proposed["path_loss_exponent"])
            if not 1.0 <= n <= 6.0:
                raise HTTPException(400, f"Computed exponent {n:.2f} is implausible; not saved.")
            st.path_loss_exponent = round(n, 3)
        st.calibrated = True
        st.calibrated_at = now
        st.updated_at = now
        stats = status["stats"] or {}
        s.add(CalibrationRecord(
            station_id=session.station_id, mode=session.mode, kind=session.kind, distance_m=session.distance_m,
            median_rssi=stats.get("median"), mean_rssi=stats.get("mean"), std_db=stats.get("std_db"),
            sample_count=status["count"], samples=status["samples"], result_rssi_at_1m=st.rssi_at_1m,
            result_path_loss_exponent=st.path_loss_exponent, quality=status["quality"], created_at=now,
        ))
        station = _station_out(st)
    session.status = "applied"
    t.reload_stations()
    await t.log_event("calibration_saved", f"Calibration saved for {station['display_name']}: A = {station['rssi_at_1m']} dBm, "
                      f"n = {station['path_loss_exponent']} ({status['quality']} quality, {status['count']} samples)", "success",
                      station_id=station["id"])
    await t.broadcaster.broadcast({"type": "calibration", "calibration": t.calibration_status()})
    await t.broadcast_state(force=True)
    return {"station": station, "session": t.calibration_status()}


@router.post("/calibration/{station_id}/manual")
async def calibration_manual(station_id: str, req: CalibrationManual, c: Container = Depends(get_container)) -> dict:
    return await update_station(station_id, StationUpdate(rssi_at_1m=req.rssi_at_1m, path_loss_exponent=req.path_loss_exponent), c)


@router.post("/calibration/{station_id}/reset")
async def calibration_reset(station_id: str, c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        st = s.get(Station, station_id)
        if st is None:
            raise HTTPException(404, "Station not found")
        st.rssi_at_1m, st.path_loss_exponent, st.calibrated, st.calibrated_at = -59.0, 2.5, False, None
        st.updated_at = time.time()
        s.add(CalibrationRecord(station_id=station_id, mode=c.tracking.mode.value, kind="reset", result_rssi_at_1m=-59.0,
                                result_path_loss_exponent=2.5, created_at=time.time()))
        out = _station_out(st)
    c.tracking.reload_stations()
    await c.tracking.broadcast_state(force=True)
    return out


@router.get("/calibration/records")
def calibration_records(c: Container = Depends(get_container)) -> list[dict]:
    with c.db.session() as s:
        rows = s.scalars(select(CalibrationRecord).order_by(CalibrationRecord.created_at.desc()).limit(100)).all()
        return [
            {"id": r.id, "station_id": r.station_id, "mode": r.mode, "kind": r.kind, "distance_m": r.distance_m, "median_rssi": r.median_rssi,
             "std_db": r.std_db, "sample_count": r.sample_count, "result_rssi_at_1m": r.result_rssi_at_1m,
             "result_path_loss_exponent": r.result_path_loss_exponent, "quality": r.quality, "created_at": r.created_at}
            for r in rows
        ]
