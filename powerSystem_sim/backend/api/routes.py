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
    _event_bundle_path,
)
from backend.integration.pipeline import run_ensemble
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


class SubstationMeta(BaseModel):
    asset_id: str
    name: str
    asset_role: str = "substation"
    voltage_kv: float | None = None
    feeder_code: str | None = None


class NetworkAugmentation(BaseModel):
    """Equivalence-preserving double-circuit split carried by a mapped scenario."""
    type: str = "double_circuit_split"
    split_line: int = Field(ge=0)
    circuits: list[int] = Field(default_factory=list)


class ScenarioIn(BaseModel):
    id: str = Field(default="CUSTOM", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    name: str = "Custom scenario"
    description: str = ""
    source: str = "flood_pipeline"
    contingencies: list[Contingency]
    network_augmentation: NetworkAugmentation | None = None
    flood_substations: list[SubstationMeta] = Field(default_factory=list)


class MappingIn(BaseModel):
    profile: str = "expected"
    event_id: str | None = None
    ensemble_size: int = Field(default=30, ge=1, le=120)
    seed: int = 7
    corridor_id: str | None = None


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


# Kerala bounding box — anything outside this is filtered from the events list
_KERALA_BBOX = (74.8, 8.2, 77.4, 12.8)  # (west, south, east, north)


def _is_kerala(bbox: list) -> bool:
    """Return True if the event bbox overlaps Kerala."""
    if not bbox or len(bbox) < 4:
        return False
    west, south, east, north = bbox
    kw, ks, ke, kn = _KERALA_BBOX
    return not (east < kw or west > ke or north < ks or south > kn)


@app.get("/integration/events")
def integration_events():
    items: list[dict] = []
    seen_ids: set[str] = set()
    events_dir = INTEGRATION_DATA / "events"
    for path in sorted(events_dir.glob("*/manifest.json")) if events_dir.exists() else []:
        manifest = json.loads(path.read_text())
        eid = manifest["event_id"]
        # Only include Kerala events; skip duplicates
        if not _is_kerala(manifest.get("bbox", [])) or eid in seen_ids:
            continue
        seen_ids.add(eid)
        sim_ready = manifest.get("simulation_ready", False)
        # Load per-event exposure summary if available
        summary_path = INTEGRATION_DATA / "events" / eid / "exposure_summary.json"
        assets_total, eligible_assets, direct_tx = 0, 0, 0
        if summary_path.exists():
            s = json.loads(summary_path.read_text())
            assets_total = s.get("assets_total", 0)
            eligible_assets = s.get("scenario_eligible_assets", 0)
            direct_tx = s.get("direct_power_transformers", 0)
            sim_ready = s.get("simulation_ready", sim_ready)
        items.append({
            "event_id": eid, "name": manifest["name"], "region": manifest["region"],
            "bbox": manifest["bbox"], "observation_dates": {"start": manifest["start"], "end": manifest["end"]},
            "assets_total": assets_total, "eligible_assets": eligible_assets,
            "direct_transformer_count": direct_tx,
            "profiles": list(PROFILES), "simulation_ready": sim_ready,
            "has_exposure_bundle": (INTEGRATION_DATA / "events" / eid / "exposure_bundle.geojson").exists(),
            "regions": [{"id": "event_extent", "name": manifest["region"], "bbox": manifest["bbox"],
                         "simulation_ready": sim_ready}],
        })
    return items


@app.post("/integration/events/{event_id}/extract-assets")
def extract_assets(event_id: str):
    """Trigger Overpass-based OSM power-infrastructure extraction for the event's AOI."""
    import subprocess, sys
    event_dir = INTEGRATION_DATA / "events" / event_id
    if not (event_dir / "manifest.json").exists():
        raise HTTPException(404, f"Unknown event '{event_id}'")
    python = sys.executable
    script = REPO_ROOT / "power_mapping" / "extract_aoi_assets.py"
    result = subprocess.run(
        [python, str(script), "--event-id", event_id],
        capture_output=True, text=True, timeout=300,
    )
    if result.returncode != 0:
        raise HTTPException(500, f"Extraction failed:\n{result.stderr[-2000:]}")
    summary_path = event_dir / "exposure_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    return {"status": "ok", "event_id": event_id, **summary, "stdout": result.stdout[-2000:]}


@app.post("/integration/events/{event_id}/extract-kseb-assets")
def extract_kseb_assets(event_id: str):
    """Extract real KSEB Kerala grid assets for a Kerala flood event.

    Uses the KSEB PSE topology layers (pse.kseb.in v3.2) instead of OSM,
    producing feeder/substation names an electrician can act on directly.
    Only applicable to events within Kerala (bbox overlaps Kerala bounds).
    """
    import subprocess, sys
    event_dir = INTEGRATION_DATA / "events" / event_id
    if not (event_dir / "manifest.json").exists():
        raise HTTPException(404, f"Unknown event '{event_id}'")
    kseb_dir = REPO_ROOT / "power_mapping" / "kseb_topology"
    if not kseb_dir.exists():
        raise HTTPException(503, "KSEB topology layers not present on this server")
    python = sys.executable
    script = REPO_ROOT / "power_mapping" / "extract_kseb_assets.py"
    result = subprocess.run(
        [python, str(script), "--event-id", event_id],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise HTTPException(500, f"KSEB extraction failed:\n{result.stderr[-2000:]}")
    summary_path = event_dir / "exposure_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    return {"status": "ok", "event_id": event_id, **summary, "stdout": result.stdout[-2000:]}


@app.get("/integration/events/{event_id}")
def integration_event(event_id: str):
    # Always prefer per-event directory if it exists (handles KSEB bundles)
    event_dir = INTEGRATION_DATA / "events" / event_id
    per_event_bundle_path = _event_bundle_path(event_id)
    if (event_dir / "manifest.json").exists():
        manifest = json.loads((event_dir / "manifest.json").read_text())
        timeline = []
        for index, row in enumerate(manifest.get("nrsc_snapshots", [])):
            snap_path = event_dir / row["path"]
            timeline.append({**row, "index": index, "geojson": json.loads(snap_path.read_text()) if snap_path.exists() else {"type": "FeatureCollection", "features": []}})
        empty = {"type": "FeatureCollection", "metadata": {"event_id": event_id, "bbox": manifest["bbox"]}, "features": []}
        flood = timeline[0]["geojson"] if timeline else empty
        exposure = json.loads(per_event_bundle_path.read_text()) if per_event_bundle_path.exists() else empty
        return {"exposure": exposure, "flood": flood, "flood_overview": flood, "timeline": timeline, "manifest": manifest}
    # Fall back to legacy global bundle
    bundle = load_exposure_bundle()
    if event_id != bundle.get("metadata", {}).get("event_id"):
        raise HTTPException(404, f"Unknown integration event '{event_id}'")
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
        return generate_mapping_batch(body.profile, body.ensemble_size, body.seed, event_id=body.event_id, corridor_id=body.corridor_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc


class EnsembleRunIn(BaseModel):
    profile: str = "expected"
    event_id: str | None = None
    ensemble_size: int = Field(default=30, ge=1, le=120)
    seed: int = 7
    policy: str = "hybrid_ml"
    corridor_id: str | None = None


@app.post("/integration/ensembles/run")
def integration_run_ensemble(body: EnsembleRunIn):
    """Run the full ensemble (all N scenarios) and persist the summary JSON.

    This is the slow step — 30 AC-verified simulations. Typical runtime is
    30-90 seconds. The summary is then readable via GET /integration/ensembles/{batch_id}.
    """
    try:
        return run_ensemble(
            profile=body.profile,
            event_id=body.event_id,
            ensemble_size=body.ensemble_size,
            seed=body.seed,
            policy=body.policy,
            corridor_id=body.corridor_id,
        )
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


def _substation_repair_h(voltage_kv: float | None) -> float:
    """Field restoration hours for a flooded KSEB substation, by voltage class."""
    kv = voltage_kv or 0
    for threshold, fraction in sorted(config.SUBSTATION_RESTORE_KV_FRACTION.items(), reverse=True):
        if kv >= threshold:
            return round(config.SUBSTATION_RESTORE_H * fraction, 1)
    return round(config.SUBSTATION_RESTORE_H * min(config.SUBSTATION_RESTORE_KV_FRACTION.values()), 1)


def _inject_substation_steps(result: dict, substations: list[dict]) -> dict:
    """Prepend flood-exposed substation restoration steps to every plan in the result."""
    if not substations:
        return result
    plans = result.get("plans") or {}
    for plan_key, plan in plans.items():
        steps = list(plan.get("steps") or [])
        # Sort substations: highest voltage first (most critical)
        subs = sorted(substations, key=lambda s: -(s.get("voltage_kv") or 0))
        base_step = 0
        t_cursor = 0.0
        injected = []
        for i, sub in enumerate(subs):
            duration = _substation_repair_h(sub.get("voltage_kv"))
            t_end = round(t_cursor + duration, 2)
            role = sub.get("asset_role", "substation").replace("_", " ")
            vkv = sub.get("voltage_kv")
            label = f"Restore {sub['name']}" + (f" ({int(vkv)} kV {role})" if vkv else f" ({role})")
            injected.append({
                "step": base_step + i + 1,
                "kind": "reenergize_substation",
                "action": {
                    "kind": "reenergize_substation",
                    "element_type": "substation_kseb",
                    "element_id": sub["asset_id"],
                    "key": f"substation_kseb_{sub['asset_id']}",
                    "label": label,
                    "duration_h": duration,
                },
                "t_end_h": t_end,
                "rationale": f"Flood-exposed KSEB {role} — inspect, dry, test insulation before re-energising.",
                "delta": {"served_mw": 0, "energized_buses": 0},
                "state": plan.get("steps", [{}])[0].get("state") if steps else plan.get("final_state"),
                "snapshot": None,
            })
            t_cursor = t_end
        # Renumber original steps and shift their t_end_h
        offset_steps = []
        for orig in steps:
            s = dict(orig)
            s["step"] = s.get("step", 0) + len(subs)
            if s.get("t_end_h") is not None:
                s["t_end_h"] = round(s["t_end_h"] + t_cursor, 2)
            offset_steps.append(s)
        plan["steps"] = injected + offset_steps
    result["plans"] = plans
    return result


@app.post("/scenarios/custom")
def custom(body: ScenarioIn):
    flood_substations = [s.model_dump(exclude_none=True) for s in body.flood_substations]
    scenario = body.model_dump(exclude_none=True, exclude={"flood_substations"})
    aug = scenario.get("network_augmentation") or {}
    errors = validate_scenario(load_network(split_line=aug.get("split_line")), scenario)
    if errors:
        raise HTTPException(422, "; ".join(errors))
    _custom[scenario["id"]] = scenario
    with _lock:
        result = run_scenario(scenario)
        save_scenario(result)
    result = _inject_substation_steps(result, flood_substations)
    return result


@app.get("/validation")
def validation():
    f = config.VALIDATION_DIR / "validation_report.json"
    if not f.exists():
        from backend.validation.crosscheck import run_all
        return jsonable(run_all())
    return json.loads(f.read_text())


@app.get("/cea/line-constants")
def cea_line_constants():
    """CEA standard line constants used to recover KSEB feeder impedance."""
    from backend.integration.kseb_electrical import CEA_BASE_MVA, LINE_PARAMS

    rows = []
    for kv in sorted(LINE_PARAMS, reverse=True):
        p = LINE_PARAMS[kv]
        rows.append({
            "voltage_kv": kv,
            "r_pu_per_km": p["r"],
            "x_pu_per_km": p["x"],
            "b_pu_per_km": p["b"],
            "conductor": p["conductor"],
            "circuit": p["circuit"],
            "derived": p["derived"],
            "derived_from_kv": p.get("derived_from_kv"),
        })

    ieee = load_network()
    xs = sorted(
        (float(r.x_ohm_per_km) * float(r.length_km))
        / ((float(ieee.bus.at[int(r.from_bus), "vn_kv"]) ** 2) / float(ieee.sn_mva))
        for _, r in ieee.line.iterrows()
    )
    n = len(xs)

    return {
        "base_mva": CEA_BASE_MVA,
        "source": "CEA, Manual on Transmission Planning Criteria 2023 - "
                  "Data for Transmission Planning Studies (line parameters, "
                  "per unit / km / circuit, at 100 MVA base)",
        "formula": "X_pu = x_pu_per_km[voltage_class] * length_km",
        "derivation_rule": "Classes CEA does not tabulate are rescaled from the "
                           "nearest published conductor by (kV_published / kV_target)^2.",
        "rows": rows,
        "ieee57_x_pu_range": {
            "lines": n,
            "min": round(xs[0], 6),
            "median": round(xs[n // 2], 6),
            "max": round(xs[-1], 6),
        },
        "limitation": "Line impedance is recoverable from these constants and KSEB "
                      "feeder lengths. Per-bus demand and generation dispatch are not "
                      "published, so a power flow on the KSEB topology is not solvable.",
    }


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
