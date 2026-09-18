"""Run scenarios end to end and persist results (JSON for the dashboard, CSV/PNG/PDF exports)."""

from __future__ import annotations

import json
import math
import time

import numpy as np
import pandas as pd

from backend import config
from backend.ml.surrogate import load_surrogate
from backend.restoration.engine import energy_not_served, kpis, run_restoration
from backend.simulation.contingency import load_scenario
from backend.simulation.damage import simulate_damage, summary
from backend.topology.layout import compute_positions, status_snapshot


def jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def available_policies() -> list[str]:
    return [p for p in config.POLICIES if p != "hybrid_ml" or load_surrogate() is not None]


def run_scenario(scenario: dict, policies: list[str] | None = None, with_snapshots: bool = True) -> dict:
    policies = policies or available_policies()
    t0 = time.time()
    damage = simulate_damage(scenario)
    positions = compute_positions(damage["net"])
    plans = {}
    for pol in policies:
        plans[pol] = run_restoration(damage, pol, surrogate=load_surrogate() if pol == "hybrid_ml" else None,
                                     with_snapshots=with_snapshots)
    comparison = compare(plans)
    return jsonable({
        "scenario": scenario,
        "damage": {**summary(damage), "snapshot": status_snapshot(damage["net"])},
        "positions": positions,
        "plans": plans,
        "comparison": comparison,
        "runtime_s": round(time.time() - t0, 2),
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
    })


def compare(plans: dict) -> dict:
    """Common-horizon comparison: ENS is integrated to the latest finishing policy."""
    if not plans:
        return {}
    horizon = max(p["curve"][-1]["t_h"] for p in plans.values())
    rows = []
    ref = plans.get("ac_only")
    for name, p in plans.items():
        total = p["final_state"]["total_load_mw"]
        k = kpis(p["curve"], total, p["initial_state"], p["final_state"], p["steps"], horizon)
        c = p["compute"]
        row = {"policy": name, **k, "stop_reason": p["stop_reason"],
               "unrepairable": len(p["outstanding"].get("unrepairable", [])), "ac_solves": c["ac_solves"],
               "opf_solves": c["opf_solves"], "wall_time_s": c["wall_time_s"], "ml_time_s": c["ml_time_s"],
               "accepted_within_top_k": c["accepted_within_top_k"], "decisions": c["decisions"]}
        if ref is not None and name != "ac_only":
            ref_ens = energy_not_served(ref["curve"], total, horizon)
            row["ens_vs_ac_only_pct"] = round(100 * (k["ens_mwh"] - ref_ens) / ref_ens, 2) if ref_ens > 1e-6 else 0.0
            row["ac_solve_reduction_pct"] = round(100 * (1 - c["ac_solves"] / max(1, ref["compute"]["ac_solves"])), 1)
            row["speedup_vs_ac_only"] = round(ref["compute"]["wall_time_s"] / max(c["wall_time_s"], 1e-6), 2)
            a = [s["action"]["id"] for s in ref["steps"]]
            b = [s["action"]["id"] for s in p["steps"]]
            same = sum(1 for x, y in zip(a, b) if x == y)
            row["same_action_same_step_pct"] = round(100 * same / max(len(a), 1), 1)
            row["action_set_jaccard"] = round(len(set(a) & set(b)) / max(len(set(a) | set(b)), 1), 3)
        rows.append(row)
    best = min(rows, key=lambda r: r["ens_mwh"])
    return {"horizon_h": round(horizon, 3), "rows": rows, "lowest_ens_policy": best["policy"]}


def scenario_dir(scenario_id: str):
    d = config.OUTPUT_DIR / scenario_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_scenario(result: dict) -> dict:
    sid = result["scenario"]["id"]
    d = scenario_dir(sid)
    (d / "results.json").write_text(json.dumps(result))
    paths = {"json": str(d / "results.json")}
    pd.DataFrame(result["comparison"]["rows"]).to_csv(d / "comparison.csv", index=False)
    paths["comparison_csv"] = str(d / "comparison.csv")
    for pol, plan in result["plans"].items():
        rows = [{"step": s["step"], "t_start_h": s["t_start_h"], "t_end_h": s["t_end_h"], "action": s["action"]["label"],
                 "kind": s["action"]["kind"], "element": s["action"]["key"], "rank": s["rank"],
                 "candidates": s["n_candidates"], "rejected": s["n_rejected"], "S": s["score"]["S"],
                 "L": s["score"]["L"], "B": s["score"]["B"], "T": s["score"]["T"], "V": s["score"]["V"], "O": s["score"]["O"],
                 "delta_served_mw": s["delta"]["served_mw"], "served_mw": s["state"]["served_mw"],
                 "served_pct": s["state"]["load_served_pct"],
                 "critical_served_pct": s["state"]["critical_served_pct"],
                 "energized_buses": s["state"]["energized_buses"],
                 "vmin_pu": s["state"]["vmin_pu"], "vmax_pu": s["state"]["vmax_pu"],
                 "max_line_loading_pct": s["state"]["max_line_loading_pct"], "losses_mw": s["state"]["losses_mw"],
                 "voltage_violations_0.95_1.05": s["state"]["voltage_violations"],
                 "verified_ac": True, "redispatched": s["redispatched"],
                 "predicted_S": (s["predicted"] or {}).get("S"), "predicted_p_feasible": (s["predicted"] or {}).get("p_feasible"),
                 "rationale": s["rationale"]} for s in plan["steps"]]
        pd.DataFrame(rows).to_csv(d / f"plan_{pol}.csv", index=False)
        pd.DataFrame(plan["dispatches"]).to_csv(d / f"crews_{pol}.csv", index=False)
    from backend.reporting.charts import scenario_charts

    paths.update(scenario_charts(result, d))
    return paths


def load_saved(scenario_id: str) -> dict | None:
    f = config.OUTPUT_DIR / scenario_id / "results.json"
    return json.loads(f.read_text()) if f.exists() else None


def run_and_save(scenario_id: str, policies=None) -> dict:
    result = run_scenario(load_scenario(scenario_id), policies)
    save_scenario(result)
    return result
