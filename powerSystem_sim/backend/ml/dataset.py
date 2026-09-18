"""Simulation-generated training data (TR-135: data scarcity -> synthetic scenarios).

A seeded ensemble of random flood-like N-k contingencies is simulated; the
AC-only restoration policy evaluates every candidate at every decision with a
full AC power flow, and each evaluation becomes one labelled sample.
The named demo scenarios S1-S6 are never used for training.
"""

from __future__ import annotations

import os
import random
import time
from multiprocessing import get_context

import numpy as np
import pandas as pd

from backend import config
from backend.ml.features import FEATURE_NAMES, candidate_features, targets
from backend.networks import reliability
from backend.networks.pglib import load_network

DATASET_PATH = config.DATA_DIR / "ml" / "dataset.csv.gz"


def random_scenario(seed: int) -> dict:
    rng = random.Random(seed)
    net = load_network()
    rel = reliability.tables()
    k = rng.choices([1, 2, 3, 4, 5, 6], weights=[2, 3, 3, 2, 1, 1])[0]
    lines, trafos = list(net.line.index), list(net.trafo.index)
    gens = [int(i) for i in net.gen.index if net.gen.at[i, "max_p_mw"] > 0]
    buses = [int(b) for b in net.bus.index if b != 1]
    chosen, cons = set(), []
    while len(cons) < k:
        kind = rng.choices(["line", "trafo", "gen", "bus", "derate"], weights=[55, 15, 12, 10, 8])[0]
        risk = rng.choice(["low", "medium", "high"])
        depth = round(rng.uniform(0.2, 2.5), 2)
        if kind == "line":
            eid = rng.choice(lines)
            c = {"component_type": "line", "id": eid, "status": "out", "repair_h": rng.choice(rel["line_durations"])}
        elif kind == "trafo":
            eid = rng.choice(trafos)
            c = {"component_type": "trafo", "id": eid, "status": "out", "repair_h": rng.choice(rel["trafo_durations"])}
        elif kind == "gen":
            eid = rng.choice(gens)
            c = {"component_type": "gen", "id": eid, "status": "out"}
        elif kind == "bus":
            eid = rng.choice(buses)
            c = {"component_type": "bus", "id": eid, "status": "out", "repair_h": config.SUBSTATION_RESTORE_H}
        else:
            et = rng.choice(["line", "gen"])
            eid = rng.choice(lines if et == "line" else gens)
            c = {"component_type": et, "id": eid, "status": "derated", "derate_pct": rng.choice([20, 30, 50])}
        tag = (c["component_type"], c["id"])
        if tag in chosen:
            continue
        chosen.add(tag)
        if c["status"] == "out" and rng.random() < 0.12:
            c["repairable"] = False        # equipment that cannot be repaired within the horizon
        cons.append({**c, "risk": risk, "flood_depth_m": depth})
    priorities = {str(rng.choice(list(net.load.index))): rng.choice([2, 3]) for _ in range(rng.randint(2, 6))}
    return {"id": f"R{seed}", "name": f"random ensemble {seed}", "source": "random_ensemble",
            "contingencies": cons, "load_priority": priorities}


def _simulate_one(seed: int) -> list[dict]:
    from backend.restoration.engine import run_restoration
    from backend.simulation.damage import simulate_damage

    scenario = random_scenario(seed)
    try:
        damage = simulate_damage(scenario)
    except Exception:
        return []
    if not damage["emergency"]["verified"]:
        return []
    rows = []

    def recorder(net, book, action, pre, result, context=None):
        feats = candidate_features(net, book, pre, [action])[0]
        row = dict(zip(FEATURE_NAMES, feats))
        row.update(targets(pre, result))
        row.update({"scenario": scenario["id"], "decision": (context or {}).get("decision", -1),
                    "phase": (context or {}).get("phase", ""), "action_id": action["id"]})
        rows.append(row)

    try:
        run_restoration(damage, "ac_only", recorder=recorder, with_snapshots=False)
    except Exception:
        return rows
    return rows


def generate(n_scenarios: int = 300, seed0: int = 1000, workers: int | None = None) -> pd.DataFrame:
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    t = time.time()
    seeds = list(range(seed0, seed0 + n_scenarios))
    rows = []
    with get_context("spawn").Pool(workers) as pool:
        for i, part in enumerate(pool.imap_unordered(_simulate_one, seeds, chunksize=1)):
            rows.extend(part)
            if (i + 1) % 25 == 0:
                print(f"  {i + 1}/{n_scenarios} scenarios, {len(rows)} samples, {time.time() - t:.0f}s", flush=True)
    df = pd.DataFrame(rows)
    DATASET_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(DATASET_PATH, index=False, compression="gzip")
    return df
