"""Candidate evaluation: simulate an action on a temporary network copy."""

from __future__ import annotations

import copy

import pandapower as pp

from backend.metrics.performance_metrics import extract_state
from backend.restoration.candidate_generator import restore_element


def evaluate_candidate(net: pp.pandapowerNet, action: dict) -> dict:
    """Apply a candidate to a copy, run AC power flow, check feasibility."""
    probe = copy.deepcopy(net)
    restore_element(probe, action)
    from backend.simulation.power_flow import run_power_flow

    converged = run_power_flow(probe)
    state = extract_state(probe, converged)

    feasible = feasiability_check(converged, state)
    return {
        "action": action,
        "converged": converged,
        "state": state,
        "feasible": feasible,
        "rejection_reason": None if feasible else _reason(converged, state),
    }


def feasiability_check(converged: bool, state: dict) -> bool:
    if not converged:
        return False
    if state["thermal_violations"] > 0:
        return False
    return True


def _reason(converged: bool, state: dict) -> str:
    if not converged:
        return "power_flow_not_converged"
    if state["thermal_violations"] > 0:
        return "thermal_violation"
    return "unknown"
