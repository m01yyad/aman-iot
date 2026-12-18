"""Evaluation runs (ground truth vs. estimate) and latency trials."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from ..deps import Container, get_container
from ..schemas import EvalCollect, EvalRunIn, LatencyStart

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])


@router.get("/runs")
def runs(c: Container = Depends(get_container)) -> dict:
    ev = c.tracking.evaluation
    return {"runs": ev.list_runs(), "collection": ev.collection_status()}


@router.post("/runs", status_code=201)
def create_run(req: EvalRunIn, c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    distance = req.physical_distance_m or t.engine.physical_distance_m
    settings = t.settings.model_dump(include={"ema_alpha", "median_window", "outlier_db", "zone_threshold_db", "zone_hysteresis_db",
                                               "zone_confirm_count", "fresh_timeout_s", "lost_timeout_s"})
    settings["stations"] = {sid: {"rssi_at_1m": s.rssi_at_1m, "path_loss_exponent": s.path_loss_exponent, "calibrated": s.calibrated}
                            for sid, s in t.engine.stations.items()}
    return t.evaluation.create_run(req.name, t.mode.value, distance, req.near_zone_fraction, req.notes, settings)


@router.get("/runs/{run_id}")
def run_detail(run_id: int, c: Container = Depends(get_container)) -> dict:
    d = c.tracking.evaluation.run_detail(run_id)
    if not d:
        raise HTTPException(404, "Run not found")
    return d


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: int, c: Container = Depends(get_container)) -> None:
    if not c.tracking.evaluation.delete_run(run_id):
        raise HTTPException(404, "Run not found")


@router.post("/runs/{run_id}/collect")
def collect(run_id: int, req: EvalCollect, c: Container = Depends(get_container)) -> dict:
    try:
        c.tracking.evaluation.start_collection(run_id, req.true_distance_m, req.samples, c.tracking.mode.value)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"collection": c.tracking.evaluation.collection_status()}


@router.post("/collect/cancel")
def cancel_collect(c: Container = Depends(get_container)) -> dict:
    c.tracking.evaluation.cancel_collection()
    return {"collection": None}


@router.get("/runs/{run_id}/export.csv")
def export_run(run_id: int, c: Container = Depends(get_container)) -> Response:
    text = c.tracking.evaluation.export_run_csv(run_id)
    if text is None:
        raise HTTPException(404, "Run not found")
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="aman_evaluation_run_{run_id}.csv"'})


@router.get("/latency")
def trials(c: Container = Depends(get_container)) -> dict:
    return {"trials": c.tracking.evaluation.list_trials(), "running": c.tracking.evaluation.trial}


@router.post("/latency/start")
def start_trial(req: LatencyStart, c: Container = Depends(get_container)) -> dict:
    t = c.tracking
    try:
        trial = t.evaluation.start_trial(req.trial_type, t.mode.value, t.snapshot(), req.station_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"running": trial}


@router.post("/latency/cancel")
def cancel_trial(c: Container = Depends(get_container)) -> dict:
    c.tracking.evaluation.cancel_trial()
    return {"running": None}


@router.get("/latency/export.csv")
def export_trials(c: Container = Depends(get_container)) -> Response:
    return Response(c.tracking.evaluation.export_trials_csv(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="aman_latency_trials.csv"'})
