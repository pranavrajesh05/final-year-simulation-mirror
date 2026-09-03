"""Baseline restoration strategies for research comparison.

- random: restore failed components in random order.
- fixed: restore in a fixed deterministic order (by type then ascending id).
Both run the same sequential AC power flow loop as the proposed strategy but
without scoring/selection, giving a fair number-of-steps comparison.
"""

from __future__ import annotations

import copy
import random

import pandapower as pp

from backend import config
from backend.metrics.performance_metrics import extract_state
from backend.restoration import candidate_generator
from backend.simulation.power_flow import run_power_flow


def run_baseline(net: pp.pandapowerNet, strategy: str, seed: int = 0) -> dict:
    working = copy.deepcopy(net)
    converged = run_power_flow(working)
    baseline = extract_state(working, converged)

    candidates = candidate_generator.generate_candidates(working)
    if strategy == "random":
        rng = random.Random(seed)
        rng.shuffle(candidates)
    else:  # fixed
        candidates = _fixed_order(candidates)

    steps = []
    for action in candidates:
        candidate_generator.restore_element(working, action)
        c = run_power_flow(working)
        state = extract_state(working, c)
        steps.append(
            {
                "action": action,
                "state": state,
                "feasible": not (state["thermal_violations"] > 0 or state["voltage_violations"] > 0),
            }
        )
        if _recovered(state):
            break

    return {
        "strategy": strategy,
        "baseline_state": baseline,
        "steps": steps,
        "final_state": steps[-1]["state"] if steps else baseline,
    }


def _fixed_order(candidates: list[dict]) -> list[dict]:
    order = {"gen": 0, "line": 1, "trafo": 2, "load": 3}
    return sorted(candidates, key=lambda c: (order.get(c["element_type"], 9), c["element_id"]))


def _recovered(state: dict) -> bool:
    return (
        state["converged"]
        and state["load_served_pct"] >= config.RESTORATION_TARGET_SERVED_PCT
        and state["thermal_violations"] == 0
    )
