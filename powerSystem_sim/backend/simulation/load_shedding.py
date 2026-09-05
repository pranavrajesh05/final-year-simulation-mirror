"""Load-shedding resolution for non-convergent post-contingency states.

When the AC power flow diverges after a severe contingency (e.g. insufficient
generation), a real grid would shed load until it can operate. This module
finds a convergent operating point by shedding load in a documented order:
loads furthest (by graph hops) from the nearest in-service source first, and
for equal distance the largest load first. Every step re-runs the actual AC
power flow, so the result is a genuine pandapower solve, not an estimate.
"""

from __future__ import annotations

import pandapower as pp

from backend.simulation.power_flow import run_power_flow
from backend.topology import topology_analysis as topo


def converge_with_load_shedding(net: pp.pandapowerNet) -> dict:
    """Run AC PF; if it diverges, shed load until a feasible point is found.

    Returns {"converged": bool, "shed_load_ids": [...], "shed_load_mw": float}
    """
    if run_power_flow(net):
        return {"converged": True, "shed_load_ids": [], "shed_load_mw": 0.0}

    shed_ids: list[int] = []
    shed_mw = 0.0

    for load_id in _shed_order(net):
        net.load.at[load_id, "in_service"] = False
        shed_ids.append(load_id)
        shed_mw += float(net.load.at[load_id, "p_mw"])
        if run_power_flow(net):
            break

    return {
        "converged": bool(net.converged) if hasattr(net, "converged") else False,
        "shed_load_ids": shed_ids,
        "shed_load_mw": shed_mw,
    }


def _shed_order(net: pp.pandapowerNet) -> list[int]:
    """Order in-service loads for shedding: far-from-source first, then size."""
    distances = topo.distance_from_sources(net)
    rows = []
    for load_id in net.load.index[net.load.in_service]:
        bus = int(net.load.at[load_id, "bus"])
        dist = distances.get(bus, 10 ** 6)
        p_mw = float(net.load.at[load_id, "p_mw"])
        rows.append((dist, -p_mw, int(load_id)))
    rows.sort(reverse=True)
    return [r[2] for r in rows]
