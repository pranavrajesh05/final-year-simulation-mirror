"""Precompute all demo scenarios (dashboard cache) and build the static backup report.

Usage: .venv/bin/python powerSystem_sim/scripts/run_demo.py [--scenarios S1 S2 ...]
Outputs: powerSystem_sim/outputs/<scenario>/ (JSON, CSV, PNG, PDF) and outputs/index.html
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config  # noqa: E402
from backend.reporting.html import build_index  # noqa: E402
from backend.reporting.pipeline import available_policies, run_and_save  # noqa: E402
from backend.simulation.contingency import list_scenarios  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", nargs="*")
    args = ap.parse_args()
    ids = args.scenarios or [s["id"] for s in list_scenarios()]
    print(f"policies: {available_policies()}")
    summary = []
    for sid in ids:
        t = time.time()
        r = run_and_save(sid)
        d = r["damage"]["damaged_state"]
        print(f"\n{sid} {r['scenario']['name']}: damaged {d['load_served_pct']:.1f}% served, "
              f"{d['energized_buses']}/57 buses, emergency: {r['damage']['emergency']['method']} ({time.time() - t:.0f}s)")
        print(f"  {'policy':<14}{'final%':>8}{'steps':>7}{'ENS MWh':>11}{'t95 h':>8}{'AC':>7}{'wall s':>8}")
        for row in r["comparison"]["rows"]:
            print(f"  {row['policy']:<14}{row['final_served_pct']:>8.1f}{row['restoration_steps']:>7}{row['ens_mwh']:>11.0f}"
                  f"{str(row['time_to_95pct_h']):>8}{row['ac_solves']:>7}{row['wall_time_s']:>8.1f}")
        summary.append({"id": sid, "name": r["scenario"]["name"], "rows": r["comparison"]["rows"]})
    (config.OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2))
    path = build_index()
    print(f"\nstatic report: {path}")
