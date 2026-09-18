"""FastAPI service for the restoration decision-support dashboard.

Run: .venv/bin/python -m uvicorn backend.api.routes:app --app-dir powerSystem_sim --port 8000
"""

from __future__ import annotations

import json
import threading

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend import config
from backend.metrics.state import extract_state, public
from backend.ml.surrogate import load_surrogate
from backend.networks import reliability
from backend.networks.pglib import element_catalog, load_network
from backend.provenance import read_manifest
from backend.reporting.pipeline import (available_policies, jsonable, load_saved, run_scenario, save_scenario)
from backend.restoration.actions import repair_candidates, switching_candidates
from backend.restoration.verification import Evaluator
from backend.simulation.contingency import list_scenarios, load_scenario, validate_scenario
from backend.simulation.damage import simulate_damage, summary
from backend.simulation.powerflow import run_ac
from backend.topology.layout import compute_positions, status_snapshot

app = FastAPI(title="Post-disaster Grid Restoration - Decision Support API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_lock = threading.Lock()
_custom: dict[str, dict] = {}


class Contingency(BaseModel):
    component_type: str
    id: int
    status: str = "out"
    derate_pct: float | None = None
    repair_h: float | None = None
    risk: str | None = None
    flood_depth_m: float | None = None
    note: str | None = None


class ScenarioIn(BaseModel):
    id: str = Field(default="CUSTOM", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    name: str = "Custom scenario"
    description: str = ""
    source: str = "flood_pipeline"
    contingencies: list[Contingency]


def _scenario(sid: str) -> dict:
    if sid in _custom:
        return _custom[sid]
    try:
        return load_scenario(sid)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/overview")
def overview():
    net = load_network()
    healthy = public(extract_state(net, run_ac(net)))
    val_file = config.VALIDATION_DIR / "validation_report.json"
    ml_file = config.MODEL_DIR / "metrics.json"
    validation = json.loads(val_file.read_text()) if val_file.exists() else None
    ml = json.loads(ml_file.read_text()) if ml_file.exists() else None
    return jsonable({
        "network": {"name": "IEEE 57-bus (PGLib-OPF v23.07)", "buses": len(net.bus), "lines": len(net.line),
                    "transformers": len(net.trafo), "generators": len(net.gen), "loads": len(net.load),
                    "total_load_mw": float(net.load.p_nominal.sum()), "reference_opf_cost": net.reference_opf_cost},
        "healthy_state": healthy,
        "policies": available_policies(),
        "scenarios": list_scenarios() + [{"id": k, "name": v["name"], "description": v.get("description"),
                                          "source": v.get("source"), "n_contingencies": len(v["contingencies"])}
                                         for k, v in _custom.items()],
        "validation": {k: {"name": c["name"], "passed": c.get("passed")} for k, c in validation["checks"].items()}
        if validation else None,
        "ml": {"dataset": ml["dataset"], "ranking": ml["ranking"],
               "feasibility": ml["classification"]["y_feasible"]} if ml else None,
        "reliability": reliability.summary(),
        "config": {"crews": config.REPAIR_CREWS, "top_k": config.TOP_K, "score_weights": config.SCORE_WEIGHTS,
                   "voltage_gate": "PGLib bus limits (0.94-1.06 pu)",
                   "load_priority_weight": config.LOAD_PRIORITY_WEIGHT,
                   "cold_load_multiplier": config.COLD_LOAD_MULTIPLIER,
                   "kpi_time_points_h": config.KPI_TIME_POINTS_H,
                   "voltage_report_band": [config.REPORT_VMIN_PU, config.REPORT_VMAX_PU],
                   "thermal_limit_pct": config.THERMAL_LIMIT_PCT},
    })


@app.get("/network")
def network():
    net = load_network()
    run_ac(net)
    return jsonable({"positions": compute_positions(net), "snapshot": status_snapshot(net),
                     "elements": element_catalog(net)})


@app.get("/scenarios")
def scenarios():
    return list_scenarios()


@app.get("/scenarios/{sid}")
def scenario(sid: str):
    return _scenario(sid)


@app.post("/scenarios/{sid}/simulate")
def simulate(sid: str):
    damage = simulate_damage(_scenario(sid))
    return jsonable({**summary(damage), "snapshot": status_snapshot(damage["net"]),
                     "positions": compute_positions(damage["net"])})


@app.get("/scenarios/{sid}/candidates")
def candidates(sid: str):
    """Blocks 6-9 at the damaged state: action space, filters, ML prediction vs AC truth."""
    damage = simulate_damage(_scenario(sid))
    net, book = damage["net"], damage["book"]
    pre = extract_state(net, run_ac(net))
    cands, filtered = switching_candidates(net, book)
    surrogate = load_surrogate()
    preds = surrogate.predict(net, book, pre, cands) if surrogate else [None] * len(cands)
    ev = Evaluator()
    rows = []
    for c, p in zip(cands, preds):
        r = ev.evaluate(net, book, c, pre)
        rows.append({"action": c, "ac": {"score": r["score"], "feasible": not r["reasons"], "reasons": r["reasons"][:3],
                                         "served_mw": r["post"]["served_mw"], "vmin_pu": r["post"]["vmin_pu"],
                                         "max_line_loading_pct": r["post"]["max_line_loading_pct"]},
                     "ml": p})
    ac_rank = sorted(range(len(rows)), key=lambda i: -rows[i]["ac"]["score"]["S"])
    for pos, i in enumerate(ac_rank):
        rows[i]["ac_rank"] = pos + 1
    if surrogate:
        ml_rank = sorted(range(len(rows)), key=lambda i: -(rows[i]["ml"]["S"] if rows[i]["ml"]["p_feasible"] >= 0.5
                                                          else rows[i]["ml"]["S"] - 1))
        for pos, i in enumerate(ml_rank):
            rows[i]["ml_rank"] = pos + 1
    return jsonable({"state": public(pre), "candidates": rows, "filtered": filtered,
                     "repairs": repair_candidates(net, book), "top_k": config.TOP_K,
                     "ac_solves": ev.ac_solves})


@app.get("/scenarios/{sid}/results")
def results(sid: str, refresh: bool = Query(False)):
    cached = None if refresh else load_saved(sid)
    if cached:
        return cached
    with _lock:
        result = run_scenario(_scenario(sid))
        save_scenario(result)
    return result


@app.post("/scenarios/custom")
def custom(body: ScenarioIn):
    scenario = body.model_dump(exclude_none=True)
    errors = validate_scenario(load_network(), scenario)
    if errors:
        raise HTTPException(422, "; ".join(errors))
    _custom[scenario["id"]] = scenario
    with _lock:
        result = run_scenario(scenario)
        save_scenario(result)
    return result


@app.get("/validation")
def validation():
    f = config.VALIDATION_DIR / "validation_report.json"
    if not f.exists():
        from backend.validation.crosscheck import run_all
        return jsonable(run_all())
    return json.loads(f.read_text())


@app.get("/ml/metrics")
def ml_metrics():
    f = config.MODEL_DIR / "metrics.json"
    if not f.exists():
        raise HTTPException(404, "Surrogate not trained yet (scripts/train_surrogate.py)")
    return json.loads(f.read_text())


@app.get("/sources")
def sources():
    return read_manifest()


EXPORTABLE = {"comparison.csv", "recovery_curves.png", "policy_comparison.png", "results.json"}


@app.get("/export/{sid}/{filename}")
def export(sid: str, filename: str):
    allowed = EXPORTABLE | {f"plan_{p}.csv" for p in config.POLICIES} | {f"crews_{p}.csv" for p in config.POLICIES}
    if filename not in allowed or not sid.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(404, "not exportable")
    path = config.OUTPUT_DIR / sid / filename
    if not path.exists():
        raise HTTPException(404, "not generated yet")
    return FileResponse(path, filename=filename)
