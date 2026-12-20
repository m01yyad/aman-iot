"""End-to-end tests through the FastAPI app (fake serial ports, temp database)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.services.observations import DataMode, Observation, ObservationKind
from tests.conftest import FakeSerial, detection_block, wait_until


@pytest.fixture
def fakes() -> dict[str, FakeSerial]:
    return {}


@pytest.fixture
def client(tmp_path: Path, fakes):
    def factory(port: str, baud: int):
        if port not in fakes:
            raise FileNotFoundError(2, "The system cannot find the file specified.")
        return fakes[port]

    cfg = AppConfig(db_path=tmp_path / "test.db", frontend_dist=tmp_path / "nodist")
    app = create_app(cfg, serial_factory=factory, serve_frontend=False)
    with TestClient(app) as c:
        c.put("/api/settings", json={"identify_on_connect": False})
        yield c


def tracking(c: TestClient):
    return c.app.state.container.tracking


def inject(c: TestClient, station: str, rssi: int | None, mode: DataMode = DataMode.HARDWARE) -> None:
    kind = ObservationKind.DETECTION if rssi is not None else ObservationKind.NOT_DETECTED
    tracking(c).submit(Observation(station, kind, mode, time.time(), rssi, "d4:e9:f4:b4:d8:96", "AMAN_CHILD_001", "TEST"))


def state(c: TestClient) -> dict:
    return c.get("/api/tracking/state").json()["tracking"]


def test_health_and_seed_data(client):
    assert client.get("/api/health").json()["status"] == "ok"
    stations = client.get("/api/stations").json()
    # A and B from the seed; Station C (laptop Bluetooth / third receiver) is registered on startup
    assert [s["id"] for s in stations] == ["Station_A", "Station_B", "Station_C"]
    assert all(not s["calibrated"] and s["rssi_at_1m"] == -59.0 and s["path_loss_exponent"] == 2.5 for s in stations)
    children = client.get("/api/children").json()
    assert children and "fictional" in children[0]["display_name"].lower()
    assert client.get("/api/devices").json()[0]["mac_address"] == "d4:e9:f4:b4:d8:96"


def test_default_mode_is_hardware_with_no_receivers(client):
    s = client.get("/api/tracking/state").json()
    assert s["mode"] == "hardware"
    assert s["tracking"]["status"] == "no_receivers"


def test_serial_to_localization_end_to_end(client, fakes):
    fakes["COM5"] = FakeSerial([detection_block("Station_B", -75)] * 4, interval=0.05)
    fakes["COM6"] = FakeSerial([detection_block("Station_A", -50)] * 4, interval=0.05)
    r = client.post("/api/ports/select", json={"ports": [{"port": "COM5"}, {"port": "COM6"}]})
    assert r.status_code == 200
    assert wait_until(lambda: state(client)["status"] == "tracking", timeout=6)
    s = state(client)
    assert s["estimate"]["rel"] < 0.4
    assert {st["station_id"]: st["port"] for st in s["stations"] if st["in_use"]} == {"Station_A": "COM6", "Station_B": "COM5"}
    assert s["total_receivers"] == 2  # Station C is not counted while its scanner is off
    assert s["estimate"]["method"] == "line"
    # selection persisted
    saved = client.get("/api/settings").json()["settings"]["selected_ports"]
    assert {p["port"] for p in saved} == {"COM5", "COM6"}
    diag = client.get("/api/diagnostics").json()
    assert {p["identified_station"] for p in diag["ports"]} == {"Station_A", "Station_B"}
    assert all(p["counters"]["detections"] >= 1 for p in diag["ports"])


def test_missing_port_reports_error(client):
    client.post("/api/ports/select", json={"ports": [{"port": "COM99", "expected_station": "Station_A"}]})
    assert wait_until(lambda: client.get("/api/diagnostics").json()["ports"][0]["state"] == "retrying")
    assert "not found" in client.get("/api/diagnostics").json()["ports"][0]["message"]


def test_duplicate_port_selection_rejected(client):
    r = client.post("/api/ports/select", json={"ports": [{"port": "COM5", "expected_station": "Station_A"},
                                                          {"port": "COM6", "expected_station": "Station_A"}]})
    assert r.status_code == 400


def test_websocket_sends_initial_state_and_live_updates(client):
    client.post("/api/system/mode", json={"mode": "simulation"})
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["type"] == "state" and first["mode"] == "simulation"
        assert ws.receive_json()["type"] == "activity_snapshot"
        inject(client, "Station_A", -55, DataMode.SIMULATION)
        types = set()
        for _ in range(30):
            types.add(ws.receive_json()["type"])
            if "measurement" in types:
                break
        assert "measurement" in types


def test_simulation_and_hardware_data_never_mix(client):
    client.post("/api/system/mode", json={"mode": "simulation"})
    t = tracking(client)
    before = t.dropped_cross_mode
    inject(client, "Station_A", -40, DataMode.HARDWARE)  # hardware data while simulating
    assert wait_until(lambda: t.dropped_cross_mode == before + 1)
    a = next(s for s in state(client)["stations"] if s["station_id"] == "Station_A")
    assert a["raw_rssi"] != -40

    # simulated detections are stored with mode=simulation only
    inject(client, "Station_A", -61, DataMode.SIMULATION)
    time.sleep(0.3)
    t.writer.flush()
    hw = client.get("/api/history/measurements", params={"mode": "hardware"}).json()["measurements"]
    sim = client.get("/api/history/measurements", params={"mode": "simulation"}).json()["measurements"]
    assert all(m["mode"] == "hardware" for m in hw) and not any(m["raw"] == -40 for m in hw)
    assert sim and all(m["mode"] == "simulation" for m in sim)

    # switching back to hardware resets in-memory state (no simulated values shown)
    client.post("/api/system/mode", json={"mode": "hardware"})
    s = state(client)
    assert all(st["raw_rssi"] is None for st in s["stations"])
    assert client.post("/api/simulation/preset", json={"preset": "near_a"}).status_code == 409


def test_simulation_controls(client):
    client.post("/api/system/mode", json={"mode": "simulation"})
    r = client.post("/api/simulation/preset", json={"preset": "near_b"})
    assert r.status_code == 200 and r.json()["simulation"]["true_rel"] > 0.8
    assert client.post("/api/simulation/transmitter", json={"enabled": False}).json()["simulation"]["transmitter_on"] is False
    r = client.post("/api/simulation/station", json={"station_id": "Station_A", "connected": False})
    assert r.json()["simulation"]["disconnected"] == ["Station_A"]
    assert wait_until(lambda: next(s for s in state(client)["stations"] if s["station_id"] == "Station_A")["online"] is False)


def test_missing_report_alert_once_and_manual_recovery(client):
    client.post("/api/system/mode", json={"mode": "simulation"})
    client.post("/api/simulation/transmitter", json={"enabled": False})
    child = client.get("/api/children").json()[0]
    r = client.post("/api/reports", json={"child_id": child["id"], "note": "Lost near gate"})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.post("/api/reports", json={"child_id": child["id"]}).status_code == 409  # one active report per child

    for _ in range(4):
        inject(client, "Station_A", -55, DataMode.SIMULATION)
        inject(client, "Station_B", -72, DataMode.SIMULATION)
        time.sleep(0.05)
    assert wait_until(lambda: client.get(f"/api/reports/{rid}").json()["alerts"])
    alerts = client.get(f"/api/reports/{rid}").json()["alerts"]
    assert [a["alert_type"] for a in alerts].count("child_detected") == 1  # no repeat per advertisement
    report = client.get(f"/api/reports/{rid}").json()
    assert report["status"] == "active"  # detection never auto-recovers
    assert report["last_known_zone"] in ("near_a", "coverage_a", "overlap")

    r = client.post(f"/api/reports/{rid}/recover", json={"note": "Reunited with family"})
    assert r.json()["status"] == "recovered"
    assert client.post(f"/api/reports/{rid}/close").status_code == 409
    events = client.get("/api/history/events", params={"mode": "simulation"}).json()["events"]
    assert {"report_created", "child_recovered"} <= {e["event_type"] for e in events}


def test_calibration_workflow(client):
    client.post("/api/system/mode", json={"mode": "simulation"})
    client.post("/api/simulation/transmitter", json={"enabled": False})  # only injected samples
    r = client.post("/api/calibration/start", json={"station_id": "Station_A", "distance_m": 1, "target_samples": 20})
    assert r.status_code == 200
    assert client.post("/api/calibration/apply").status_code == 400  # insufficient samples
    for v in [-61, -62, -60, -63, -61, -62, -61, -60, -62, -61] * 2:
        inject(client, "Station_A", v, DataMode.SIMULATION)
    assert wait_until(lambda: client.get("/api/calibration").json()["session"]["status"] == "complete")
    sess = client.get("/api/calibration").json()["session"]
    assert sess["proposed"]["rssi_at_1m"] == -61 and sess["quality"] == "good"
    st = client.post("/api/calibration/apply").json()["station"]
    assert st["calibrated"] and st["rssi_at_1m"] == -61
    # persisted in SQLite
    assert next(s for s in client.get("/api/stations").json() if s["id"] == "Station_A")["rssi_at_1m"] == -61
    assert client.get("/api/calibration/records").json()[0]["kind"] == "reference_1m"
    # reset
    st = client.post("/api/calibration/Station_A/reset").json()
    assert st["rssi_at_1m"] == -59 and not st["calibrated"]


def test_settings_validation(client):
    assert client.put("/api/settings", json={"ema_alpha": 0.5}).json()["settings"]["ema_alpha"] == 0.5
    assert client.put("/api/settings", json={"ema_alpha": 0}).status_code == 422
    assert client.put("/api/settings", json={"fresh_timeout_s": 20, "lost_timeout_s": 10}).status_code == 422
    # mode cannot be changed through generic settings
    client.put("/api/settings", json={"operating_mode": "simulation"})
    assert client.get("/api/settings").json()["settings"]["operating_mode"] == "hardware"


def test_map_and_station_positions_persist(client):
    r = client.put("/api/map", json={"physical_distance_m": 6.5, "stations": [{"id": "Station_A", "map_x": 200, "map_y": 300}]})
    assert r.status_code == 200
    m = client.get("/api/map").json()
    assert m["physical_distance_m"] == 6.5
    a = next(s for s in m["stations"] if s["id"] == "Station_A")
    assert (a["map_x"], a["map_y"]) == (200, 300)
    assert tracking(client).engine.physical_distance_m == 6.5


def test_children_crud_and_constraints(client):
    dev = client.get("/api/devices").json()[0]
    r = client.post("/api/children", json={"child_code": "DEMO-002", "display_name": "Second Demo", "ble_device_id": dev["id"]})
    assert r.status_code == 201
    assert client.post("/api/children", json={"child_code": "DEMO-002", "display_name": "Dup"}).status_code == 409
    cid = r.json()["id"]
    assert client.put(f"/api/children/{cid}", json={"child_code": "DEMO-002", "display_name": "Renamed"}).json()["display_name"] == "Renamed"
    assert client.delete(f"/api/children/{cid}").status_code == 204


def test_history_clear_requires_confirmation(client):
    assert client.post("/api/history/clear", json={"confirm": "yes"}).status_code == 400
    r = client.post("/api/history/clear", json={"confirm": "CLEAR", "mode": "simulation"})
    assert r.status_code == 200


def test_evaluation_run_with_simulated_ground_truth(client):
    client.post("/api/system/mode", json={"mode": "simulation"})
    client.post("/api/simulation/transmitter", json={"enabled": False})
    run = client.post("/api/evaluation/runs", json={"name": "unit test", "physical_distance_m": 4}).json()
    assert run["mode"] == "simulation"
    client.post(f"/api/evaluation/runs/{run['id']}/collect", json={"true_distance_m": 1.0, "samples": 3})
    for _ in range(4):
        inject(client, "Station_A", -55, DataMode.SIMULATION)
        inject(client, "Station_B", -70, DataMode.SIMULATION)
        time.sleep(0.05)
    assert wait_until(lambda: client.get(f"/api/evaluation/runs/{run['id']}").json()["metrics"]["samples"] >= 3)
    d = client.get(f"/api/evaluation/runs/{run['id']}").json()
    assert d["metrics"]["mae_m"] is not None and d["points"][0]["true_distance_m"] == 1.0
    csv_text = client.get(f"/api/evaluation/runs/{run['id']}/export.csv").text
    assert "true_distance_m" in csv_text and "est_distance_m" in csv_text
