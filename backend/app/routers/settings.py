"""Runtime settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import ValidationError

from ..config import RuntimeSettings
from ..deps import Container, get_container

router = APIRouter(prefix="/api/settings", tags=["settings"])

READ_ONLY = {"operating_mode", "selected_ports", "settings_version"}  # changed through dedicated endpoints


@router.get("")
def get_settings(c: Container = Depends(get_container)) -> dict:
    return {"settings": c.settings.get().model_dump(), "defaults": RuntimeSettings().model_dump()}


@router.put("")
async def update_settings(patch: dict[str, Any] = Body(...), c: Container = Depends(get_container)) -> dict:
    old = c.settings.get()
    clean = {k: v for k, v in patch.items() if k not in READ_ONLY}
    try:
        new = c.settings.update(clean)
    except ValidationError as exc:
        msgs = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'settings'}: {e['msg']}" for e in exc.errors())
        raise HTTPException(422, msgs) from exc
    c.tracking.apply_settings(new, old)
    await c.tracking.broadcast_state(force=True)
    return {"settings": new.model_dump()}


@router.post("/reset")
async def reset_settings(c: Container = Depends(get_container)) -> dict:
    old = c.settings.get()
    new = c.settings.reset()
    c.tracking.apply_settings(new, old)
    await c.tracking.broadcast_state(force=True)
    return {"settings": new.model_dump()}
