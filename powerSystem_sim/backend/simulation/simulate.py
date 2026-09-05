"""High-level post-contingency simulation facade."""

from __future__ import annotations

import pandapower as pp

from backend.simulation import load_shedding, results


def simulate_state(net: pp.pandapowerNet, shed_on_divergence: bool = True) -> dict:
    """Run the post-contingency simulation and return the full state.

    If the AC power flow diverges and shed_on_divergence is set, load is shed
    (documented order) until a feasible operating point is reached, and the
    shed load is reported on the state.
    """
    from backend.simulation.power_flow import run_power_flow

    converged = run_power_flow(net)
    shed = {"converged": True, "shed_load_ids": [], "shed_load_mw": 0.0}
    if not converged and shed_on_divergence:
        shed = load_shedding.converge_with_load_shedding(net)

    state = results.simulation_state(net, shed["converged"])
    state["shed_load_ids"] = shed["shed_load_ids"]
    state["shed_load_mw"] = shed["shed_load_mw"]
    return state
