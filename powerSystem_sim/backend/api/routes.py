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
from backend.integration.mapper import (
    INTEGRATION_DATA, PROFILES, REPO_ROOT, event_summary, generate_mapping_batch, load_exposure_bundle,
)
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
    repairable: bool = True
    risk: str | None = None
    flood_depth_m: float | None = None
    note: str | None = None
    source_event_id: str | None = None
    source_asset_ids: list[str] = Field(default_factory=list)
    exposure_evidence: str | None = None
    damage_rule_id: str | None = None
    mapping_batch_id: str | None = None
    mapping_method: str | None = None
    mapping_seed: int | None = None
    proxy_criticality_stratum: str | None = None
    assumption_ids: list[str] = Field(default_factory=list)


class ScenarioIn(BaseModel):
    id: str = Field(default="CUSTOM", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    name: str = "Custom scenario"
    description: str = ""
    source: str = "flood_pipeline"
    contingencies: list[Contingency]


class MappingIn(BaseModel):
    profile: str = "expected"
    ensemble_size: int = Field(default=30, ge=1, le=120)
    seed: int = 7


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


@app.get("/integration/events")
def integration_events():
    items = [{
        **event_summary(),
        "profiles": list(PROFILES),
        "regions": [
            {"id": "observed_extent", "name": "Available NRSC extent", "bbox": [75.71717094, 9.24393922, 76.63967381, 11.86827229], "simulation_ready": False},
            {"id": "north", "name": "Northern observed extent", "bbox": [75.71717094, 10.75, 76.63967381, 11.86827229], "simulation_ready": False},
            {"id": "central", "name": "Central observed extent", "bbox": [75.71717094, 9.75, 76.63967381, 10.75], "simulation_ready": False},
            {"id": "eloor", "name": "Eloor / Kochi integration AOI", "bbox": [76.25457295, 10.00062666, 76.39142705, 10.13537334], "simulation_ready": True},
            {"id": "south", "name": "Southern observed extent", "bbox": [75.71717094, 9.24393922, 76.63967381, 9.75], "simulation_ready": False},
        ],
    }]
    events_dir = INTEGRATION_DATA / "events"
    for path in sorted(events_dir.glob("*/manifest.json")) if events_dir.exists() else []:
        manifest = json.loads(path.read_text())
        items.append({
            "event_id": manifest["event_id"], "name": manifest["name"], "region": manifest["region"],
            "bbox": manifest["bbox"], "observation_dates": {"start": manifest["start"], "end": manifest["end"]},
            "assets_total": 0, "eligible_assets": 0, "direct_transformer_count": 0,
            "profiles": list(PROFILES), "simulation_ready": manifest.get("simulation_ready", False),
            "regions": [{"id": "event_extent", "name": manifest["region"], "bbox": manifest["bbox"],
                         "simulation_ready": manifest.get("simulation_ready", False)}],
        })
    return items


@app.get("/integration/events/{event_id}")
def integration_event(event_id: str):
    bundle = load_exposure_bundle()
    if event_id != bundle.get("metadata", {}).get("event_id"):
        event_dir = INTEGRATION_DATA / "events" / event_id
        manifest_path = event_dir / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(404, f"Unknown integration event '{event_id}'")
        manifest = json.loads(manifest_path.read_text())
        timeline = []
        for index, row in enumerate(manifest.get("nrsc_snapshots", [])):
            path = event_dir / row["path"]
            timeline.append({**row, "index": index, "geojson": json.loads(path.read_text())})
        empty = {"type": "FeatureCollection", "metadata": {"event_id": event_id, "bbox": manifest["bbox"]}, "features": []}
        return {"exposure": empty, "flood": timeline[0]["geojson"] if timeline else empty,
                "flood_overview": timeline[0]["geojson"] if timeline else empty,
                "timeline": timeline, "manifest": manifest}
    flood_path = INTEGRATION_DATA / "nrsc_flood_showcase.geojson"
    flood = json.loads(flood_path.read_text()) if flood_path.exists() else {"type": "FeatureCollection", "features": []}
    statewide_path = REPO_ROOT / "kerala_flood_09082026.geojson"
    statewide = json.loads(statewide_path.read_text()) if statewide_path.exists() else flood
    return {"exposure": bundle, "flood": flood, "flood_overview": statewide}


@app.get("/integration/events/{event_id}/timeline/{index}/image")
def integration_timeline_image(event_id: str, index: int, collection: str = Query("sentinel-1-grd")):
    if collection not in {"sentinel-1-grd", "sentinel-2-l2a"}:
        raise HTTPException(404, "Unknown Sentinel collection")
    event_dir = INTEGRATION_DATA / "events" / event_id
    manifest_path = event_dir / "manifest.json"
    if not manifest_path.exists(): raise HTTPException(404, "Unknown ingested event")
    rows = json.loads(manifest_path.read_text()).get("sentinel", {}).get(collection, [])
    if index < 0 or index >= len(rows): raise HTTPException(404, "Timeline image not available")
    path = event_dir / rows[index]["path"]
    if not path.exists() or path.parent != event_dir: raise HTTPException(404, "Timeline image not available")
    return FileResponse(path)


@app.get("/integration/events/{event_id}/image")
def integration_event_image(event_id: str):
    bundle = load_exposure_bundle()
    if event_id != bundle.get("metadata", {}).get("event_id"):
        raise HTTPException(404, f"Unknown integration event '{event_id}'")
    path = INTEGRATION_DATA / "eloor_s1_flood_h3.png"
    if not path.exists():
        raise HTTPException(404, "Event image not available")
    return FileResponse(path)


@app.post("/integration/map")
def integration_map(body: MappingIn):
    try:
        return generate_mapping_batch(body.profile, body.ensemble_size, body.seed)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/integration/ensembles/{batch_id}")
def integration_ensemble(batch_id: str):
    if not batch_id.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(404, "Invalid batch id")
    path = INTEGRATION_DATA / "batches" / f"{batch_id}_summary.json"
    if not path.exists():
        raise HTTPException(404, "Ensemble has not been run")
    return json.loads(path.read_text())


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
