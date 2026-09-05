"""AC power-flow wrapper with convergence diagnosis."""

from __future__ import annotations

import pandapower as pp

from backend import config

NON_CONVERGENCE_DIAGNOSIS = {
    "check_connectivity": "Network is electrically disconnected "
    "(islands without a source / slack).",
    "generation": "Generation is insufficient to supply the connected load.",
    "voltage": "Severe voltage problems prevent convergence.",
    "general": "Operating point infeasible under the current configuration.",
}


def run_power_flow(net: pp.pandapowerNet) -> bool:
    """Run AC power flow and return convergence."""
    try:
        pp.runpp(
            net,
            algorithm="nr",
            init="auto",
            max_iteration=50,
            numba=False,
            check_connectivity=True,
        )
        return bool(net.converged)
    except pp.powerflow.LoadflowNotConverged:
        return False
    except Exception:
        return False


def diagnose_non_convergence(net: pp.pandapowerNet) -> str:
    """Best-effort reason the network did not converge."""
    from backend.topology.topology_analysis import energized_regions

    regions = energized_regions(net)
    unsourced = [r for r in regions if not r["has_source"]]
    if unsourced:
        return NON_CONVERGENCE_DIAGNOSIS["check_connectivity"]

    total_gen = float(net.gen.loc[net.gen.in_service, "p_mw"].sum())
    total_ext = float(
        net.ext_grid.loc[net.ext_grid.in_service, "vm_pu"].shape[0]
    ) if hasattr(net, "ext_grid") else 0
    total_load = float(net.load.loc[net.load.in_service, "p_mw"].sum())
    if total_ext == 0 and total_gen < total_load:
        return NON_CONVERGENCE_DIAGNOSIS["generation"]

    return NON_CONVERGENCE_DIAGNOSIS["general"]
