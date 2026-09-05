"""Sequential restoration engine.

Implements the iterative Observe -> Evaluate -> Act loop (plan section 49).
At each step every candidate is simulated on a network copy, scored, and the
best feasible action is committed to the working network. Each committed step
is optionally OPF-verified.
"""

from __future__ import annotations

import copy

import pandapower as pp

from backend import config
from backend.metrics.performance_metrics import extract_state
from backend.restoration import candidate_generator, candidate_evaluator, opf_verifier, scoring
from backend.simulation.power_flow import run_power_flow
from backend.topology.layout import status_snapshot


def run_restoration(net: pp.pandapowerNet, opf_verify: bool = True) -> dict:
    working = copy.deepcopy(net)
    converged = run_power_flow(working)
    baseline = extract_state(working, converged)

    steps = []
    for step_index in range(config.MAX_RESTORATION_STEPS):
        candidates = candidate_generator.generate_candidates(working)
        if not candidates:
            break

        before = extract_state(working, run_power_flow(working))

        scored = []
        for action in candidates:
            evaluation = candidate_evaluator.evaluate_candidate(working, action)
            score = scoring.score_candidate(before, evaluation["state"])
            scored.append({**evaluation, **score})

        feasible = [c for c in scored if c["feasible"]]
        if not feasible:
            break

        best = max(feasible, key=lambda c: c["score"])
        if best["score"] <= 0:
            break

        candidate_generator.restore_element(working, best["action"])
        recomputed_converged = run_power_flow(working)
        state = extract_state(working, recomputed_converged)

        verification = opf_verifier.verify_stage(working) if opf_verify else None

        steps.append(
            {
                "step": step_index + 1,
                "action": best["action"],
                "score": best["score"],
                "feasible": best["feasible"],
                "state": state,
                "layout": status_snapshot(working),
                "opf": verification,
                "candidates_evaluated": len(scored),
                "feasible_candidates": len(feasible),
            }
        )

        if _recovered(state):
            break

    return {
        "baseline_state": baseline,
        "steps": steps,
        "final_state": steps[-1]["state"] if steps else baseline,
        "stopped_because": _stop_reason(steps, baseline),
    }


def _recovered(state: dict) -> bool:
    return (
        state["converged"]
        and state["load_served_pct"] >= config.RESTORATION_TARGET_SERVED_PCT
        and state["thermal_violations"] == 0
    )


def _stop_reason(steps: list[dict], baseline: dict) -> str:
    if not steps:
        return "no_feasible_restoration"
    if _recovered(steps[-1]["state"]):
        return "target_recovery_achieved"
    if len(steps) >= config.MAX_RESTORATION_STEPS:
        return "max_steps"
    return "no_feasible_restoration"
