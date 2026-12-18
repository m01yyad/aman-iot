"""Simulation-mode controls (rejected while in Real Hardware mode)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..deps import Container, get_container
from ..schemas import SimNoise, SimPosition, SimPreset, SimStation, SimToggle
from ..services.observations import DataMode

router = APIRouter(prefix="/api/simulation", tags=["simulation"])


def _sim(c: Container):
    if c.tracking.mode != DataMode.SIMULATION:
        raise HTTPException(409, "Simulation controls are only available in Simulation mode.")
    return c.tracking.simulation


async def _done(c: Container) -> dict:
    c.tracking._request_refresh_threadsafe()
    return {"simulation": c.tracking.simulation.state()}


@router.get("")
def state(c: Container = Depends(get_container)) -> dict:
    return {"active": c.tracking.mode == DataMode.SIMULATION, "simulation": c.tracking.simulation.state()}


@router.post("/position")
async def position(req: SimPosition, c: Container = Depends(get_container)) -> dict:
    _sim(c).set_position(req.x, req.y)
    return await _done(c)


@router.post("/preset")
async def preset(req: SimPreset, c: Container = Depends(get_container)) -> dict:
    _sim(c).set_preset(req.preset)
    return await _done(c)


@router.post("/transmitter")
async def transmitter(req: SimToggle, c: Container = Depends(get_container)) -> dict:
    _sim(c).transmitter_on = req.enabled
    return await _done(c)


@router.post("/station")
async def station(req: SimStation, c: Container = Depends(get_container)) -> dict:
    sim = _sim(c)
    if req.station_id not in c.tracking.engine.stations:
        raise HTTPException(404, "Unknown station")
    if req.connected:
        sim.disconnected.discard(req.station_id)
    else:
        sim.disconnected.add(req.station_id)
    return await _done(c)


@router.post("/autowalk")
async def autowalk(req: SimToggle, c: Container = Depends(get_container)) -> dict:
    sim = _sim(c)
    if req.enabled:
        sim.start_autowalk()
    else:
        sim.autowalk = False
    return await _done(c)


@router.post("/noise")
async def noise(req: SimNoise, c: Container = Depends(get_container)) -> dict:
    _sim(c).noise_db = req.noise_db
    return await _done(c)
