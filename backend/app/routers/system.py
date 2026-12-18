"""System status, operating mode and live tracking state."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query

from ..config import APP_VERSION
from ..deps import Container, get_container
from ..schemas import ModeRequest
from ..services.observations import DataMode

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": APP_VERSION, "time": time.time()}


@router.get("/system/status")
def system_status(c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    snap = t.snapshot()
    return {
        "version": APP_VERSION,
        "mode": t.mode.value,
        "uptime_s": round(time.time() - t.started_at, 1),
        "websocket_clients": c.broadcaster.client_count,
        "tracking_status": snap["status"],
        "operational_receivers": snap["operational_receivers"],
        "total_receivers": snap["total_receivers"],
        "has_receivers": t.source.has_receivers,
        "active_reports": len(t.alerts.active_reports),
        "dropped_cross_mode_observations": t.dropped_cross_mode,
    }


@router.post("/system/mode")
async def set_mode(req: ModeRequest, c: Container = Depends(get_container)) -> dict:
    await c.tracking.set_mode(DataMode(req.mode))
    return {"mode": c.tracking.mode.value}


@router.get("/tracking/state")
def tracking_state(c: Container = Depends(get_container)) -> dict:
    return c.tracking.state_message()


@router.get("/tracking/rssi-history")
def rssi_history(seconds: float = Query(120, ge=10, le=900), c: Container = Depends(get_container)) -> dict:
    return {"mode": c.tracking.mode.value, "measurements": c.tracking.engine.rssi_history(time.time(), seconds)}


@router.get("/activity")
def recent_activity(limit: int = Query(50, ge=1, le=150), c: Container = Depends(get_container)) -> dict:
    return {"mode": c.tracking.mode.value, "events": list(c.tracking.activity)[:limit]}
