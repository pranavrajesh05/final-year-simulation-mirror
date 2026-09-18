"""Electrical state extraction (architecture block 5 metrics) and violation sets."""

from __future__ import annotations

import math

import numpy as np

from backend import config
from backend.topology.graph import energized_buses, islands


def _f(v, nd=4):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, nd) if math.isfinite(v) else None


def bus_voltage_limits(net):
    if config.USE_CASE_VOLTAGE_LIMITS and "min_vm_pu" in net.bus and net.bus.min_vm_pu.notna().all():
        return net.bus.min_vm_pu, net.bus.max_vm_pu
    lo = net.bus.vn_kv * 0 + 0.94
    return lo, lo * 0 + 1.06


def violations(net, converged: bool) -> dict:
    """Violation sets keyed by element, with magnitudes (used by the gate)."""
    if not converged:
        return {"converged": False, "voltage": {}, "thermal": {}, "gen_p": {}, "gen_q": {}}
    live = energized_buses(net)
    vmin, vmax = bus_voltage_limits(net)
    voltage = {}
    for b in live:
        v = float(net.res_bus.at[b, "vm_pu"])
        excess = max(float(vmin[b]) - v, v - float(vmax[b]), 0.0)
        if excess > config.VOLTAGE_TOL_PU:
            voltage[f"bus:{b}"] = excess

    thermal = {}
    for et, res in (("line", net.res_line), ("trafo", net.res_trafo)):
        loading = res.loading_percent[net[et].in_service]
        for idx, val in loading.dropna().items():
            if val > config.THERMAL_LIMIT_PCT + 1e-6:
                thermal[f"{et}:{idx}"] = float(val) - config.THERMAL_LIMIT_PCT

    gen_p, gen_q = {}, {}
    for idx, g in net.gen.iterrows():
        if not g.in_service or int(g.bus) not in live:
            continue
        p, q = float(net.res_gen.at[idx, "p_mw"]), float(net.res_gen.at[idx, "q_mvar"])
        ep = max(float(g.min_p_mw) - p, p - float(g.max_p_mw), 0.0)
        eq = max(float(g.min_q_mvar) - q, q - float(g.max_q_mvar), 0.0)
        if ep > config.GEN_P_TOL_MW:
            gen_p[f"gen:{idx}"] = ep
        if eq > config.GEN_Q_TOL_MVAR:
            gen_q[f"gen:{idx}"] = eq
    return {"converged": True, "voltage": voltage, "thermal": thermal, "gen_p": gen_p, "gen_q": gen_q}


def priority_weight(net):
    return net.load.priority.map(lambda p: config.LOAD_PRIORITY_WEIGHT.get(int(p), 1.0))


def extract_state(net, converged: bool) -> dict:
    nominal = float(net.load.p_nominal.sum())
    weights = priority_weight(net)
    weighted_total = float((weights * net.load.p_nominal).sum())
    critical = net.load.priority >= config.CRITICAL_PRIORITY
    critical_total = float(net.load.loc[critical, "p_nominal"].sum())
    n_bus = len(net.bus)
    viol = violations(net, converged)
    if not converged:
        return {
            "converged": False, "total_load_mw": round(nominal, 2), "served_mw": 0.0,
            "unsupplied_mw": round(nominal, 2), "load_served_pct": 0.0,
            "energized_buses": 0, "energized_bus_pct": 0.0, "total_buses": n_bus,
            "vmin_pu": None, "vmax_pu": None, "max_line_loading_pct": None,
            "max_trafo_loading_pct": None, "losses_mw": None, "generation_mw": 0.0,
            "voltage_violations": 0, "gate_voltage_violations": 0, "overloaded_branches": 0,
            "gen_limit_violations": 0, "islands": 0, "dark_buses": n_bus,
            "weighted_served_mw": 0.0, "weighted_total_mw": round(weighted_total, 2),
            "critical_served_mw": 0.0, "critical_total_mw": round(critical_total, 2),
            "critical_served_pct": 0.0 if critical_total else 100.0,
            "state_class": "SEVERE BLACKOUT", "violations": viol,
            "overloaded": [], "voltage_violation_buses": [],
        }

    live = energized_buses(net)
    load_live = net.load.in_service & net.load.bus.isin(live)
    served = float(net.load.loc[load_live, "p_mw"].sum())
    vm = net.res_bus.vm_pu.loc[sorted(live)] if live else net.res_bus.vm_pu.iloc[:0]
    band = vm[(vm < config.REPORT_VMIN_PU - 1e-6) | (vm > config.REPORT_VMAX_PU + 1e-6)]
    line_ld = net.res_line.loading_percent[net.line.in_service].dropna()
    trafo_ld = net.res_trafo.loading_percent[net.trafo.in_service].dropna()
    losses = float(np.nansum(net.res_line.pl_mw.values) + np.nansum(net.res_trafo.pl_mw.values))
    energized_islands = [c for c in islands(net) if c & live]

    served_by_load = net.load.p_mw.where(load_live, 0.0)
    weighted_served = float((weights * served_by_load).sum())
    critical_served = float(served_by_load[critical].sum())

    state = {
        "converged": True,
        "total_load_mw": round(nominal, 2),
        "weighted_served_mw": round(weighted_served, 2),
        "weighted_total_mw": round(weighted_total, 2),
        "critical_served_mw": round(critical_served, 2),
        "critical_total_mw": round(critical_total, 2),
        "critical_served_pct": round(100.0 * critical_served / critical_total, 2) if critical_total else 100.0,
        "served_mw": round(served, 2),
        "unsupplied_mw": round(nominal - served, 2),
        "load_served_pct": round(100.0 * served / nominal, 2),
        "energized_buses": len(live),
        "energized_bus_pct": round(100.0 * len(live) / n_bus, 2),
        "total_buses": n_bus,
        "vmin_pu": _f(vm.min()) if len(vm) else None,
        "vmax_pu": _f(vm.max()) if len(vm) else None,
        "max_line_loading_pct": _f(line_ld.max(), 2) if len(line_ld) else None,
        "max_trafo_loading_pct": _f(trafo_ld.max(), 2) if len(trafo_ld) else None,
        "losses_mw": _f(losses, 2),
        "generation_mw": _f(np.nansum(net.res_gen.p_mw.values), 2),
        "voltage_violations": int(len(band)),
        "voltage_violation_buses": [int(b) for b in band.index],
        "gate_voltage_violations": len(viol["voltage"]),
        "overloaded_branches": len(viol["thermal"]),
        "overloaded": sorted(viol["thermal"]),
        "gen_limit_violations": len(viol["gen_p"]) + len(viol["gen_q"]),
        "islands": len(energized_islands),
        "dark_buses": n_bus - len(live),
        "violations": viol,
    }
    state["state_class"] = classify(state)
    return state


def classify(state: dict) -> str:
    clean = (state["gate_voltage_violations"] + state["overloaded_branches"] + state["gen_limit_violations"]) == 0
    for name, min_served, need_clean in config.CLASSIFICATION_RULES:
        if state["load_served_pct"] >= min_served and (clean or not need_clean):
            return name
    return "SEVERE BLACKOUT"


def public(state: dict) -> dict:
    """JSON view without the internal violation dict."""
    return {k: v for k, v in state.items() if k != "violations"}
