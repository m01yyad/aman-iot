"""Face recognition MVP: store face descriptors and log camera sightings.

Recognition itself runs in the browser (face-api.js) on the laptop camera.
The backend only keeps a 128-number descriptor per child (no photos, no
video, nothing leaves the machine) and records "seen on camera X" events in
the activity log. Cameras A, B and C are demonstration positions that all
share the laptop's single webcam.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..deps import Container, get_container
from ..models import Child, FaceProfile
from ..schemas import CameraSightingIn, FaceIn

router = APIRouter(prefix="/api", tags=["faces"])

CAMERAS = {
    "A": "Camera A (courtyard, near Station A)",
    "B": "Camera B (courtyard, near Station B)",
    "C": "Camera C (prayer hall, near Station C)",
}


@router.get("/faces")
def list_faces(c: Container = Depends(get_container)) -> list[dict]:
    """Descriptors of children whose face was registered (used for matching in the browser)."""
    with c.db.session() as s:
        rows = s.scalars(select(FaceProfile).options(selectinload(FaceProfile.child)).order_by(FaceProfile.child_id)).all()
        return [
            {"child_id": f.child_id, "child_code": f.child.child_code, "display_name": f.child.display_name, "descriptor": f.descriptor}
            for f in rows
        ]


@router.put("/children/{child_id}/face")
def save_face(child_id: int, req: FaceIn, c: Container = Depends(get_container)) -> dict:
    if not req.consent:
        raise HTTPException(400, "Guardian consent is required before registering a face")
    now = time.time()
    with c.db.session() as s:
        ch = s.get(Child, child_id)
        if ch is None:
            raise HTTPException(404, "Child not found")
        if ch.face is None:
            ch.face = FaceProfile(descriptor=req.descriptor, samples=req.samples, consent_at=now, created_at=now)
        else:
            ch.face.descriptor = req.descriptor
            ch.face.samples = req.samples
            ch.face.consent_at = now
        ch.updated_at = now
    return {"child_id": child_id, "has_face": True}


@router.delete("/children/{child_id}/face", status_code=204)
def delete_face(child_id: int, c: Container = Depends(get_container)) -> None:
    with c.db.session() as s:
        f = s.get(FaceProfile, child_id)
        if f is not None:
            s.delete(f)


@router.post("/camera/sightings", status_code=201)
async def camera_sighting(req: CameraSightingIn, c: Container = Depends(get_container)) -> dict:
    with c.db.session() as s:
        ch = s.get(Child, req.child_id)
        if ch is None or ch.face is None:
            raise HTTPException(404, "No registered face for this child")
        name, code = ch.display_name, ch.child_code
    label = f"Camera {req.camera}"
    event = await c.tracking.log_event(
        "camera_sighting",
        f"{name} seen on {label}",
        severity="warning",
        details={"camera": req.camera, "camera_label": CAMERAS[req.camera], "child_id": req.child_id,
                 "child_code": code, "display_name": name, "distance": round(req.distance, 3)},
    )
    return event
