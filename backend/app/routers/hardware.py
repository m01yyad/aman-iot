"""Serial ports, hardware connection management and diagnostics."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ..deps import Container, get_container
from ..schemas import PortSelectRequest
from ..services.observations import DataMode
from ..services.serial_manager import PortSelection, list_serial_ports

router = APIRouter(prefix="/api", tags=["hardware"])

TROUBLESHOOTING = [
    {"issue": "Port is already in use", "fix": "Close the Arduino IDE Serial Monitor / Serial Plotter, PuTTY or any other program using the COM port. AMAN retries automatically."},
    {"issue": "No COM port appears", "fix": "Use a data-capable USB cable, install the CP210x or CH340 driver, then press Refresh."},
    {"issue": "Garbled characters", "fix": "The firmware uses 115200 baud. Check the baud rate in Settings, then press Restart board."},
    {"issue": "Station connected but child never detected", "fix": "Power the child ESP32 (power bank), keep it within range, and check that it runs Aman_Child.ino."},
    {"issue": "Both ports report the same station", "fix": "Both boards run the same sketch. Upload Aman_Station_A.ino to one board and Aman_Station_B.ino to the other."},
    {"issue": "Station not identified", "fix": "Press Restart board to read the boot banner, or assign the expected station to the port."},
]


@router.get("/ports")
def ports(c: Container = Depends(get_container)) -> dict:
    try:
        available = list_serial_ports()
        error = None
    except Exception as exc:  # noqa: BLE001
        available, error = [], f"Could not enumerate serial ports: {exc}"
    selected = {p.port: p.expected_station for p in c.tracking.settings.selected_ports}
    workers = {w["port"]: w for w in c.tracking.serial.diagnostics()}
    for p in available:
        p["selected"] = p["device"] in selected
        p["expected_station"] = selected.get(p["device"])
        p["worker"] = workers.get(p["device"])
    missing = [
        {"device": port, "description": "Not currently present", "selected": True, "expected_station": exp, "worker": workers.get(port), "missing": True}
        for port, exp in selected.items()
        if port not in {p["device"] for p in available}
    ]
    return {
        "mode": c.tracking.mode.value,
        "available": available + missing,
        "selected": [{"port": k, "expected_station": v} for k, v in selected.items()],
        "baud_rate": c.tracking.settings.baud_rate,
        "error": error,
        "troubleshooting": TROUBLESHOOTING,
    }


@router.post("/ports/select")
async def select_ports(req: PortSelectRequest, c: Container = Depends(get_container)) -> dict:
    selections = [PortSelection(p.port.strip(), p.expected_station or None) for p in req.ports]
    try:
        await c.tracking.select_ports(selections)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    note = None
    if c.tracking.mode != DataMode.HARDWARE:
        note = "Saved. Ports open when you switch to Real Hardware mode."
    return {"selected": [{"port": s.port, "expected_station": s.expected_station} for s in selections], "note": note}


def _worker_or_404(c: Container, port: str):
    if c.tracking.mode != DataMode.HARDWARE:
        raise HTTPException(409, "Serial ports are only open in Real Hardware mode.")
    w = c.tracking.serial.worker(port)
    if w is None:
        raise HTTPException(404, f"{port} is not selected.")
    return w


@router.post("/ports/{port}/reconnect")
def reconnect(port: str, c: Container = Depends(get_container)) -> dict:
    _worker_or_404(c, port).request_reconnect()
    return {"port": port, "action": "reconnect"}


@router.post("/ports/{port}/reset")
def reset_board(port: str, c: Container = Depends(get_container)) -> dict:
    _worker_or_404(c, port).request_reset()
    return {"port": port, "action": "reset", "note": "Restart pulse sent. The station prints its boot banner within ~2 s."}


@router.get("/diagnostics")
def diagnostics(logs: bool = Query(True), c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    snap = t.snapshot()
    return {
        "mode": t.mode.value,
        "ports": t.serial.diagnostics(include_logs=logs) if t.mode == DataMode.HARDWARE else [],
        "stations": snap["stations"],
        "tracking_status": snap["status"],
        "troubleshooting": TROUBLESHOOTING,
    }


@router.post("/diagnostics/clear")
def clear_logs(port: str | None = None, c: Container = Depends(get_container)) -> dict:
    c.tracking.serial.clear_logs(port)
    return {"cleared": port or "all"}
