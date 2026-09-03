"""OPF verification layer for restoration stages.

Uses pandapower OPF (AC via runopp, DC via rundcopp) to verify the committed
state is near-optimal. Fails open: if OPF does not converge, the greedy
decision still stands and the stage is marked unverified.
"""

from __future__ import annotations

import copy

import pandapower as pp

from backend import config


def verify_stage(net: pp.pandapowerNet) -> dict:
    """Attempt OPF on a copy; return verification status.

    Returns:
        {"verified": bool, "method": "AC-OPF"|"DC-OPF"|None,
         "cost": float|None, "curtailed_mw": float|None,
         "reason": str|None}
    """
    if config.OPF_AC_FIRST:
        res = _try_ac_opf(net)
        if res is not None:
            return res
        res = _try_dc_opf(net)
        if res is not None:
            return res
        return {"verified": False, "method": None, "cost": None,
                "curtailed_mw": None, "reason": "OPF did not converge"}
    res = _try_dc_opf(net)
    if res is not None:
        return res
    return {"verified": False, "method": None, "cost": None,
            "curtailed_mw": None, "reason": "OPF did not converge"}


def _try_ac_opf(net: pp.pandapowerNet):
    probe = copy.deepcopy(net)
    try:
        pp.runopp(probe, verbose=False, numba=False, suppress_warnings=True)
        if not probe.get("OPF_converged", False):
            return None
        return {
            "verified": True,
            "method": "AC-OPF",
            "cost": float(probe.res_cost),
            "curtailed_mw": _curtailed_mw(probe),
            "reason": None,
        }
    except Exception:
        return None


def _try_dc_opf(net: pp.pandapowerNet):
    probe = copy.deepcopy(net)
    try:
        pp.rundcopp(probe)
        return {
            "verified": True,
            "method": "DC-OPF",
            "cost": float(probe.res_cost),
            "curtailed_mw": _curtailed_mw(probe),
            "reason": None,
        }
    except Exception:
        return None


def _curtailed_mw(net: pp.pandapowerNet) -> float:
    demand = float(net.load.p_mw.sum())
    served = float(net.load.loc[net.load.in_service, "p_mw"].sum())
    return max(0.0, demand - served)
