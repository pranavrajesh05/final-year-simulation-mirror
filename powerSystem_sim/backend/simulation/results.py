"""Structured simulation results."""

from __future__ import annotations

import pandapower as pp


def simulation_state(net: pp.pandapowerNet, converged: bool) -> dict:
    """Assemble the full SimulationState (metrics + topology + status)."""
    from backend.metrics.performance_metrics import classify_state, extract_state
    from backend.topology import topology_analysis as topo

    state = extract_state(net, converged)
    state["state_class"] = classify_state(state)
    state["diagnosis"] = None if converged else _diagnose(net)
    state["out_of_service"] = _out_of_service(net)
    state["disconnected_loads"] = topo.disconnected_loads(net)
    state["energized_regions"] = topo.energized_regions(net)
    return state


def _out_of_service(net: pp.pandapowerNet) -> dict:
    return {
        "lines": _ids(net.line),
        "trafos": _ids(net.trafo) if hasattr(net, "trafo") else [],
        "gens": _ids(net.gen),
        "loads": _ids(net.load),
    }


def _ids(table) -> list:
    return [int(i) for i in table.index[~table.in_service]]


def _diagnose(net: pp.pandapowerNet) -> str:
    from backend.simulation.power_flow import diagnose_non_convergence

    return diagnose_non_convergence(net)
