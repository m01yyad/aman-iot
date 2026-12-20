"""System evaluation: ground truth vs. estimate, and latency trials.

The operator measures the transmitter's physical distance from Station A
(ground truth, entered manually) and the system records the software's
estimates while the transmitter stays at that spot. Metrics are computed
only from recorded data; nothing is fabricated.
"""

from __future__ import annotations

import csv
import io
import math
import statistics
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from ..config import RIYADH_TZ
from ..database import Database
from ..models import EvaluationRun, EvaluationSample, LatencyTrial

LATENCY_TIMEOUT_S = 300.0


def true_zone(true_distance_m: float, physical_distance_m: float, near_fraction: float) -> str:
    """Ground-truth zone from the measured position along the A-B line."""
    if physical_distance_m <= 0:
        return "unknown"
    rel = true_distance_m / physical_distance_m
    if rel <= near_fraction:
        return "near_a"
    if rel >= 1.0 - near_fraction:
        return "near_b"
    return "overlap"


def normalize_zone(zone: str | None) -> str:
    return {"coverage_a": "near_a", "coverage_b": "near_b", "coverage_c": "near_c"}.get(zone or "unknown", zone or "unknown")


def compute_metrics(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """MAE / RMSE / bias of distance estimates, zone accuracy, RSSI spread."""
    n = len(samples)
    est = [s for s in samples if s.get("est_distance_m") is not None]
    errors = [s["est_distance_m"] - s["true_distance_m"] for s in est]
    zone_ok = [normalize_zone(s.get("est_zone")) == s["true_zone"] for s in samples]
    ra = [s["rssi_a_raw"] for s in samples if s.get("rssi_a_raw") is not None]
    rb = [s["rssi_b_raw"] for s in samples if s.get("rssi_b_raw") is not None]
    return {
        "samples": n,
        "samples_with_estimate": len(est),
        "estimate_rate": round(len(est) / n, 3) if n else None,
        "mae_m": round(statistics.fmean(abs(e) for e in errors), 3) if errors else None,
        "rmse_m": round(math.sqrt(statistics.fmean(e * e for e in errors)), 3) if errors else None,
        "bias_m": round(statistics.fmean(errors), 3) if errors else None,
        "max_abs_error_m": round(max(abs(e) for e in errors), 3) if errors else None,
        "zone_accuracy": round(sum(zone_ok) / n, 3) if n else None,
        "rssi_a_mean": round(statistics.fmean(ra), 2) if ra else None,
        "rssi_a_std": round(statistics.pstdev(ra), 2) if len(ra) > 1 else None,
        "rssi_b_mean": round(statistics.fmean(rb), 2) if rb else None,
        "rssi_b_std": round(statistics.pstdev(rb), 2) if len(rb) > 1 else None,
    }


def _iso(ts: float | None) -> tuple[str, str]:
    if ts is None:
        return "", ""
    from datetime import datetime, timezone

    return (
        datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds"),
        datetime.fromtimestamp(ts, tz=RIYADH_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    )


@dataclass
class Collection:
    run_id: int
    true_distance_m: float
    target: int
    physical_distance_m: float
    near_fraction: float
    mode: str
    count: int = 0
    last_estimate_t: float | None = None
    started_at: float = 0.0


class EvaluationService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.collection: Collection | None = None
        self.trial: dict[str, Any] | None = None

    # ------------------------------------------------------------- runs
    def create_run(self, name: str, mode: str, physical_distance_m: float, near_fraction: float, notes: str | None, settings: dict) -> dict:
        with self.db.session() as s:
            run = EvaluationRun(
                name=name,
                mode=mode,
                physical_distance_m=physical_distance_m,
                near_zone_fraction=near_fraction,
                notes=notes,
                settings_snapshot=settings,
                created_at=time.time(),
            )
            s.add(run)
            s.flush()
            return self._run_summary(run, [])

    def list_runs(self) -> list[dict]:
        with self.db.session() as s:
            runs = s.scalars(select(EvaluationRun).order_by(EvaluationRun.created_at.desc())).all()
            return [self._run_summary(r, [self._sample_dict(x) for x in r.samples]) for r in runs]

    def run_detail(self, run_id: int) -> dict | None:
        with self.db.session() as s:
            run = s.get(EvaluationRun, run_id)
            if not run:
                return None
            samples = [self._sample_dict(x) for x in sorted(run.samples, key=lambda x: x.ts)]
            summary = self._run_summary(run, samples)
            groups: dict[float, list[dict]] = {}
            for smp in samples:
                groups.setdefault(smp["true_distance_m"], []).append(smp)
            summary["points"] = [
                {"true_distance_m": d, "true_zone": g[0]["true_zone"], **compute_metrics(g),
                 "est_mean_m": round(statistics.fmean([x["est_distance_m"] for x in g if x["est_distance_m"] is not None]), 3)
                 if any(x["est_distance_m"] is not None for x in g) else None}
                for d, g in sorted(groups.items())
            ]
            summary["samples_list"] = samples
            return summary

    def delete_run(self, run_id: int) -> bool:
        with self.db.session() as s:
            run = s.get(EvaluationRun, run_id)
            if not run:
                return False
            s.delete(run)
        if self.collection and self.collection.run_id == run_id:
            self.collection = None
        return True

    def _run_summary(self, run: EvaluationRun, samples: list[dict]) -> dict:
        return {
            "id": run.id,
            "name": run.name,
            "mode": run.mode,
            "physical_distance_m": run.physical_distance_m,
            "near_zone_fraction": run.near_zone_fraction,
            "notes": run.notes,
            "created_at": run.created_at,
            "settings_snapshot": run.settings_snapshot,
            "metrics": compute_metrics(samples),
        }

    @staticmethod
    def _sample_dict(x: EvaluationSample) -> dict:
        return {
            "id": x.id,
            "ts": x.ts,
            "true_distance_m": x.true_distance_m,
            "true_zone": x.true_zone,
            "est_distance_m": x.est_distance_m,
            "est_rel": x.est_rel,
            "est_zone": x.est_zone,
            "status": x.status,
            "rssi_a_raw": x.rssi_a_raw,
            "rssi_b_raw": x.rssi_b_raw,
            "rssi_a_smoothed": x.rssi_a_smoothed,
            "rssi_b_smoothed": x.rssi_b_smoothed,
        }

    # -------------------------------------------------------- collection
    def start_collection(self, run_id: int, true_distance_m: float, samples: int, mode: str) -> Collection:
        with self.db.session() as s:
            run = s.get(EvaluationRun, run_id)
            if not run:
                raise LookupError("Evaluation run not found")
            if run.mode != mode:
                raise ValueError(f"This run was recorded in {run.mode} mode; switch modes or create a new run.")
            if not 0 <= true_distance_m <= run.physical_distance_m:
                raise ValueError(f"True distance must be between 0 and {run.physical_distance_m} m")
            self.collection = Collection(run.id, true_distance_m, samples, run.physical_distance_m, run.near_zone_fraction, mode, started_at=time.time())
        return self.collection

    def cancel_collection(self) -> None:
        self.collection = None

    def on_detection(self, snap: dict[str, Any]) -> dict | None:
        """Called after each detection is processed. Records one sample."""
        c = self.collection
        if not c or snap.get("_mode") != c.mode:
            return None
        if not snap.get("detected"):
            return None
        stations = {s["station_id"]: s for s in snap["stations"]}
        pair = snap.get("pair") or []
        a = stations.get(pair[0]) if pair else None
        b = stations.get(pair[1]) if len(pair) > 1 else None
        est = snap.get("estimate")
        # Use the physical distance of the run (ground truth scale).
        est_distance = est["rel"] * c.physical_distance_m if est else None
        row = EvaluationSample(
            run_id=c.run_id,
            ts=time.time(),
            true_distance_m=c.true_distance_m,
            true_zone=true_zone(c.true_distance_m, c.physical_distance_m, c.near_fraction),
            est_distance_m=round(est_distance, 3) if est_distance is not None else None,
            est_rel=est["rel"] if est else None,
            est_zone=snap.get("zone"),
            status=snap["status"],
            rssi_a_raw=a["raw_rssi"] if a and a["freshness"] == "fresh" else None,
            rssi_b_raw=b["raw_rssi"] if b and b["freshness"] == "fresh" else None,
            rssi_a_smoothed=a["smoothed_rssi"] if a and a["freshness"] == "fresh" else None,
            rssi_b_smoothed=b["smoothed_rssi"] if b and b["freshness"] == "fresh" else None,
        )
        with self.db.session() as s:
            s.add(row)
        c.count += 1
        if c.count >= c.target:
            self.collection = None
        return self.collection_status()

    def collection_status(self) -> dict | None:
        c = self.collection
        if not c:
            return None
        return {"run_id": c.run_id, "true_distance_m": c.true_distance_m, "target": c.target, "count": c.count}

    # ----------------------------------------------------------- latency
    def start_trial(self, trial_type: str, mode: str, snap: dict[str, Any], station_id: str | None = None) -> dict:
        if trial_type not in ("detection", "signal_loss", "reconnection"):
            raise ValueError("Unknown trial type")
        if trial_type == "detection" and snap.get("detected"):
            raise ValueError("The transmitter is currently detected. Switch it off and wait for 'signal lost' before starting this trial.")
        if trial_type == "signal_loss" and not snap.get("detected"):
            raise ValueError("The transmitter must be detected before measuring signal-loss latency.")
        if trial_type == "reconnection":
            if not station_id:
                raise ValueError("Select the station whose USB cable you will reconnect.")
            st = next((s for s in snap["stations"] if s["station_id"] == station_id), None)
            if st and st["online"]:
                raise ValueError("Unplug the station first; start the trial right before plugging it back in.")
        with self.db.session() as s:
            row = LatencyTrial(mode=mode, trial_type=trial_type, station_id=station_id, started_at=time.time(), status="running")
            s.add(row)
            s.flush()
            self.trial = {"id": row.id, "trial_type": trial_type, "station_id": station_id, "started_at": row.started_at, "mode": mode}
        return dict(self.trial)

    def cancel_trial(self) -> None:
        if self.trial:
            self._finish_trial("cancelled", None)

    def check_trial(self, snap: dict[str, Any], now: float) -> dict | None:
        t = self.trial
        if not t:
            return None
        done = False
        if t["trial_type"] == "detection":
            done = bool(snap.get("detected"))
        elif t["trial_type"] == "signal_loss":
            done = snap.get("status") == "signal_lost"
        elif t["trial_type"] == "reconnection":
            st = next((s for s in snap["stations"] if s["station_id"] == t["station_id"]), None)
            done = bool(st and st["online"])
        if done:
            return self._finish_trial("completed", now)
        if now - t["started_at"] > LATENCY_TIMEOUT_S:
            return self._finish_trial("timeout", None)
        return None

    def _finish_trial(self, status: str, now: float | None) -> dict:
        t = self.trial
        assert t is not None
        self.trial = None
        with self.db.session() as s:
            row = s.get(LatencyTrial, t["id"])
            if row:
                row.status = status
                if now is not None:
                    row.completed_at = now
                    row.latency_s = round(now - row.started_at, 2)
                return self._trial_dict(row)
        return {**t, "status": status}

    def list_trials(self) -> list[dict]:
        with self.db.session() as s:
            return [self._trial_dict(r) for r in s.scalars(select(LatencyTrial).order_by(LatencyTrial.started_at.desc())).all()]

    @staticmethod
    def _trial_dict(r: LatencyTrial) -> dict:
        return {
            "id": r.id,
            "mode": r.mode,
            "trial_type": r.trial_type,
            "station_id": r.station_id,
            "started_at": r.started_at,
            "completed_at": r.completed_at,
            "latency_s": r.latency_s,
            "status": r.status,
        }

    # ------------------------------------------------------------- export
    def export_run_csv(self, run_id: int) -> str | None:
        detail = self.run_detail(run_id)
        if not detail:
            return None
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["# AMAN evaluation run", detail["name"], f"mode={detail['mode']}", f"physical_distance_m={detail['physical_distance_m']}"])
        w.writerow(["# Ground truth columns are measured physically by the operator; est_* columns are software output."])
        w.writerow(["sample_id", "utc", "riyadh_time", "true_distance_m", "true_zone", "est_distance_m", "est_rel", "est_zone", "status",
                    "rssi_a_raw", "rssi_b_raw", "rssi_a_smoothed", "rssi_b_smoothed", "abs_error_m"])
        for smp in detail["samples_list"]:
            utc, riy = _iso(smp["ts"])
            err = abs(smp["est_distance_m"] - smp["true_distance_m"]) if smp["est_distance_m"] is not None else ""
            w.writerow([smp["id"], utc, riy, smp["true_distance_m"], smp["true_zone"], smp["est_distance_m"], smp["est_rel"], smp["est_zone"],
                        smp["status"], smp["rssi_a_raw"], smp["rssi_b_raw"], smp["rssi_a_smoothed"], smp["rssi_b_smoothed"],
                        round(err, 3) if err != "" else ""])
        w.writerow([])
        w.writerow(["# Summary per position"])
        w.writerow(["true_distance_m", "true_zone", "samples", "est_mean_m", "mae_m", "rmse_m", "bias_m", "zone_accuracy", "rssi_a_std", "rssi_b_std"])
        for p in detail["points"]:
            w.writerow([p["true_distance_m"], p["true_zone"], p["samples"], p["est_mean_m"], p["mae_m"], p["rmse_m"], p["bias_m"],
                        p["zone_accuracy"], p["rssi_a_std"], p["rssi_b_std"]])
        m = detail["metrics"]
        w.writerow(["# Overall", "", m["samples"], "", m["mae_m"], m["rmse_m"], m["bias_m"], m["zone_accuracy"], m["rssi_a_std"], m["rssi_b_std"]])
        return buf.getvalue()

    def export_trials_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["trial_id", "mode", "trial_type", "station_id", "started_utc", "started_riyadh", "latency_s", "status"])
        for t in self.list_trials():
            utc, riy = _iso(t["started_at"])
            w.writerow([t["id"], t["mode"], t["trial_type"], t["station_id"] or "", utc, riy, t["latency_s"] if t["latency_s"] is not None else "", t["status"]])
        return buf.getvalue()
