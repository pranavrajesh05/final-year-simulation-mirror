"""Compact ensemble execution and representative-run selection."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from backend.integration.mapper import INTEGRATION_DATA, generate_mapping_batch, save_mapping_batch
from backend.reporting.pipeline import run_scenario, save_scenario


def _plan_metrics(result: dict, policy: str) -> dict:
    plan = result["plans"][policy]
    kpi = next(row for row in result["comparison"]["rows"] if row["policy"] == policy)
    initial, final = plan["initial_state"], plan["final_state"]
    times = [point["t_h"] for point in plan["curve"] if point["served_mw"] >= 0.9 * final["total_load_mw"]]
    states = [step["state"] for step in plan["steps"]]
    return {
        "scenario_id": result["scenario"]["id"],
        "converged": bool(final.get("converged")),
        "initial_served_pct": initial["load_served_pct"],
        "final_served_pct": final["load_served_pct"],
        "ens_mwh": kpi["ens_mwh"],
        "time_to_90_pct_h": min(times) if times else None,
        "restoration_duration_h": plan["curve"][-1]["t_h"],
        "minimum_voltage_pu": min(
            [state["vmin_pu"] for state in states if state.get("vmin_pu") is not None]
            + ([initial["vmin_pu"]] if initial.get("vmin_pu") is not None else [])
        ),
        "maximum_loading_pct": max(
            [state["max_line_loading_pct"] for state in states if state.get("max_line_loading_pct") is not None]
            + ([initial["max_line_loading_pct"]] if initial.get("max_line_loading_pct") is not None else [])
        ),
        "stop_reason": plan["stop_reason"],
    }


def _representative_index(rows: list[dict]) -> int:
    fields = ("initial_served_pct", "ens_mwh", "time_to_90_pct_h", "final_served_pct")
    matrix = []
    for row in rows:
        matrix.append([float(row[field]) if row[field] is not None else math.inf for field in fields])
    data = np.asarray(matrix, dtype=float)
    finite = np.where(np.isfinite(data), data, np.nan)
    medians = np.nanmedian(finite, axis=0)
    scales = np.nanmax(finite, axis=0) - np.nanmin(finite, axis=0)
    scales = np.where((~np.isfinite(scales)) | (scales == 0), 1.0, scales)
    filled = np.where(np.isfinite(data), data, medians + 10 * scales)
    distances = np.abs((filled - medians) / scales).sum(axis=1)
    return int(np.argmin(distances))


def _percentiles(rows: list[dict]) -> dict:
    fields = (
        "initial_served_pct", "final_served_pct", "ens_mwh", "time_to_90_pct_h",
        "restoration_duration_h", "minimum_voltage_pu", "maximum_loading_pct",
    )
    result = {}
    for field in fields:
        values = [float(row[field]) for row in rows if row[field] is not None and math.isfinite(float(row[field]))]
        result[field] = None if not values else {
            "p10": round(float(np.percentile(values, 10)), 6),
            "p50": round(float(np.percentile(values, 50)), 6),
            "p90": round(float(np.percentile(values, 90)), 6),
        }
    return result


def run_ensemble(
    profile: str,
    event_id: str | None = None,
    ensemble_size: int = 30,
    seed: int = 7,
    policy: str = "hybrid_ml",
    corridor_id: str | None = None,
) -> dict:
    batch = generate_mapping_batch(profile, ensemble_size, seed, event_id=event_id, corridor_id=corridor_id)
    batch_path = save_mapping_batch(batch)
    rows = []
    for mapping in batch["mappings"]:
        try:
            result = run_scenario(mapping["scenario"], policies=[policy], with_snapshots=False)
            metrics = _plan_metrics(result, policy)
        except Exception as exc:  # failures are data, never silently discarded
            metrics = {
                "scenario_id": mapping["scenario"]["id"], "converged": False,
                "initial_served_pct": None, "final_served_pct": None, "ens_mwh": None,
                "time_to_90_pct_h": None, "restoration_duration_h": None,
                "minimum_voltage_pu": None, "maximum_loading_pct": None,
                "stop_reason": f"simulation error: {type(exc).__name__}: {exc}",
            }
        rows.append({
            "mapping_index": mapping["mapping_index"],
            "criticality_stratum": mapping["criticality_stratum"],
            "proxy_line_ids": mapping["proxy_line_ids"],
            **metrics,
        })

    successful = [row for row in rows if row["initial_served_pct"] is not None]
    if not successful:
        raise RuntimeError("Every ensemble member failed; see compact run rows for errors")
    representative_row = successful[_representative_index(successful)]
    representative_mapping = next(
        item for item in batch["mappings"] if item["mapping_index"] == representative_row["mapping_index"]
    )
    representative = run_scenario(representative_mapping["scenario"], with_snapshots=True)
    save_scenario(representative)
    summary = {
        "batch_id": batch["batch_id"],
        "batch_file": str(batch_path),
        "profile": profile,
        "policy_for_ensemble": policy,
        "runs": rows,
        "percentiles": _percentiles(successful),
        "failed_runs": len(rows) - len(successful),
        "representative_mapping_index": representative_row["mapping_index"],
        "representative_scenario_id": representative_mapping["scenario"]["id"],
    }
    output = INTEGRATION_DATA / "batches" / f"{batch['batch_id']}_summary.json"
    output.write_text(json.dumps(summary, indent=2) + "\n")
    return summary
