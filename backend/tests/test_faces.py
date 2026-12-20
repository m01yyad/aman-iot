"""Face recognition MVP API: descriptor storage, consent, sightings."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app

DESC = [0.01 * (i % 7) for i in range(128)]


@pytest.fixture
def client(tmp_path: Path):
    cfg = AppConfig(db_path=tmp_path / "faces.db", frontend_dist=tmp_path / "nodist")
    app = create_app(cfg, serial_factory=lambda p, b: (_ for _ in ()).throw(FileNotFoundError(p)), serve_frontend=False)
    with TestClient(app) as c:
        yield c


def child_id(c: TestClient) -> int:
    return c.get("/api/children").json()[0]["id"]


def test_register_requires_consent_and_valid_descriptor(client):
    cid = child_id(client)
    assert client.put(f"/api/children/{cid}/face", json={"descriptor": DESC, "consent": False}).status_code == 400
    assert client.put(f"/api/children/{cid}/face", json={"descriptor": DESC[:10], "consent": True}).status_code == 422
    assert client.put("/api/children/9999/face", json={"descriptor": DESC, "consent": True}).status_code == 404
    assert client.get("/api/children").json()[0]["has_face"] is False
    assert client.get("/api/faces").json() == []


def test_register_list_replace_delete(client):
    cid = child_id(client)
    r = client.put(f"/api/children/{cid}/face", json={"descriptor": DESC, "samples": 5, "consent": True})
    assert r.status_code == 200
    assert client.get("/api/children").json()[0]["has_face"] is True
    faces = client.get("/api/faces").json()
    assert len(faces) == 1 and faces[0]["child_id"] == cid and len(faces[0]["descriptor"]) == 128
    assert faces[0]["display_name"] == "Demo Child (fictional)"
    new = [0.5] * 128
    client.put(f"/api/children/{cid}/face", json={"descriptor": new, "consent": True})
    assert client.get("/api/faces").json()[0]["descriptor"] == new
    assert client.delete(f"/api/children/{cid}/face").status_code == 204
    assert client.get("/api/faces").json() == []
    assert client.get("/api/children").json()[0]["has_face"] is False


def test_sighting_logs_activity_event(client):
    cid = child_id(client)
    assert client.post("/api/camera/sightings", json={"child_id": cid, "camera": "A", "distance": 0.3}).status_code == 404
    client.put(f"/api/children/{cid}/face", json={"descriptor": DESC, "consent": True})
    assert client.post("/api/camera/sightings", json={"child_id": cid, "camera": "D", "distance": 0.3}).status_code == 422
    r = client.post("/api/camera/sightings", json={"child_id": cid, "camera": "B", "distance": 0.31})
    assert r.status_code == 201
    ev = r.json()
    assert ev["event_type"] == "camera_sighting"
    assert ev["message"] == "Demo Child (fictional) seen on Camera B"
    assert ev["details"]["camera"] == "B"
    activity = client.get("/api/activity").json()
    events = activity["events"] if isinstance(activity, dict) else activity
    assert any(e["event_type"] == "camera_sighting" for e in events)


def test_deleting_child_removes_face(client):
    r = client.post("/api/children", json={"child_code": "T-1", "display_name": "Test child"})
    cid = r.json()["id"]
    client.put(f"/api/children/{cid}/face", json={"descriptor": DESC, "consent": True})
    assert client.delete(f"/api/children/{cid}").status_code == 204
    assert all(f["child_id"] != cid for f in client.get("/api/faces").json())
