"""Registered children and BLE devices (fictional demonstration data by default)."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from ..deps import Container, get_container
from ..models import BleDevice, Child, MissingReport
from ..schemas import ChildIn, ChildOut, DeviceIn, DeviceOut

router = APIRouter(prefix="/api", tags=["registry"])


def child_out(ch: Child) -> dict:
    active = next((r.id for r in ch.reports if r.status == "active"), None)
    return ChildOut(
        id=ch.id, child_code=ch.child_code, display_name=ch.display_name, age=ch.age, clothing=ch.clothing, notes=ch.notes,
        ble_device_id=ch.ble_device_id, created_at=ch.created_at, updated_at=ch.updated_at,
        device_name=ch.ble_device.device_name if ch.ble_device else None, active_report_id=active,
        has_face=ch.face is not None,
    ).model_dump()


@router.get("/children")
def list_children(c: Container = Depends(get_container)) -> list[dict]:
    with c.db.session() as s:
        rows = s.scalars(select(Child).options(selectinload(Child.ble_device), selectinload(Child.reports), selectinload(Child.face)).order_by(Child.id)).all()
        return [child_out(x) for x in rows]


@router.post("/children", status_code=201)
def create_child(req: ChildIn, c: Container = Depends(get_container)) -> dict:
    now = time.time()
    try:
        with c.db.session() as s:
            if req.ble_device_id is not None and s.get(BleDevice, req.ble_device_id) is None:
                raise HTTPException(400, "Assigned BLE device does not exist")
            ch = Child(**req.model_dump(), created_at=now, updated_at=now)
            s.add(ch)
            s.flush()
            s.refresh(ch)
            return child_out(ch)
    except IntegrityError as exc:
        raise HTTPException(409, "A child with this identifier already exists") from exc


@router.put("/children/{child_id}")
def update_child(child_id: int, req: ChildIn, c: Container = Depends(get_container)) -> dict:
    try:
        with c.db.session() as s:
            ch = s.get(Child, child_id)
            if ch is None:
                raise HTTPException(404, "Child not found")
            if req.ble_device_id is not None and s.get(BleDevice, req.ble_device_id) is None:
                raise HTTPException(400, "Assigned BLE device does not exist")
            for k, v in req.model_dump().items():
                setattr(ch, k, v)
            ch.updated_at = time.time()
            s.flush()
            s.refresh(ch)
            out = child_out(ch)
    except IntegrityError as exc:
        raise HTTPException(409, "A child with this identifier already exists") from exc
    c.tracking.alerts.refresh()
    return out


@router.delete("/children/{child_id}", status_code=204)
def delete_child(child_id: int, c: Container = Depends(get_container)) -> None:
    with c.db.session() as s:
        ch = s.get(Child, child_id)
        if ch is None:
            raise HTTPException(404, "Child not found")
        if any(r.status == "active" for r in s.scalars(select(MissingReport).where(MissingReport.child_id == child_id))):
            raise HTTPException(409, "Close the active missing report before deleting this profile")
        s.delete(ch)
    c.tracking.alerts.refresh()


@router.get("/devices")
def list_devices(c: Container = Depends(get_container)) -> list[dict]:
    with c.db.session() as s:
        return [DeviceOut.model_validate(d).model_dump() for d in s.scalars(select(BleDevice).order_by(BleDevice.id)).all()]


@router.post("/devices", status_code=201)
def create_device(req: DeviceIn, c: Container = Depends(get_container)) -> dict:
    try:
        with c.db.session() as s:
            d = BleDevice(**req.model_dump(), created_at=time.time())
            s.add(d)
            s.flush()
            return DeviceOut.model_validate(d).model_dump()
    except IntegrityError as exc:
        raise HTTPException(409, "A device with this name already exists") from exc


@router.put("/devices/{device_id}")
def update_device(device_id: int, req: DeviceIn, c: Container = Depends(get_container)) -> dict:
    try:
        with c.db.session() as s:
            d = s.get(BleDevice, device_id)
            if d is None:
                raise HTTPException(404, "Device not found")
            for k, v in req.model_dump().items():
                setattr(d, k, v)
            s.flush()
            out = DeviceOut.model_validate(d).model_dump()
    except IntegrityError as exc:
        raise HTTPException(409, "A device with this name already exists") from exc
    c.tracking.alerts.refresh()
    return out


@router.delete("/devices/{device_id}", status_code=204)
def delete_device(device_id: int, c: Container = Depends(get_container)) -> None:
    with c.db.session() as s:
        d = s.get(BleDevice, device_id)
        if d is None:
            raise HTTPException(404, "Device not found")
        s.delete(d)
    c.tracking.alerts.refresh()
