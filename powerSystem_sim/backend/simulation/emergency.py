"""Emergency control: minimum load shedding + generator redispatch via OPF.

The objective is generation cost plus VOLL x shed MW, subject to AC network
limits (bus voltage limits, branch ratings, generator P/Q limits). Loads keep
a constant power factor when shed. AC-OPF is tried first; DC-OPF is a flagged
fallback; a proportional shedding loop is the last resort. Every result is
re-verified with an AC power flow and the method is reported.
"""

from __future__ import annotations

import copy
import warnings

import numpy as np
import pandapower as pp

from backend import config
from backend.metrics.state import violations
from backend.simulation.powerflow import assign_references, run_ac

OPF_V_MARGIN_PU = 0.003
OPF_P_MARGIN_MW = 2.0
OPF_LOADING_MARGIN_PCT = 1.0


def _has_violations(viol: dict) -> bool:
    return (not viol["converged"]) or any(viol[k] for k in ("voltage", "thermal", "gen_p", "gen_q"))


def _prepare_opf(net, shed_loads: bool, max_frac=None, q_frac=None):
    """Loads are shed at constant power factor: Q is held at q_nominal * q_frac
    (fixed-point iterated by the caller), P is controllable in [0, max_frac * p_nominal]."""
    opf = copy.deepcopy(net)
    assign_references(opf)
    opf.gen["controllable"] = opf.gen.in_service & (opf.gen.max_p_mw >= 0)
    opf.gen["min_p_mw"] = opf.gen["min_p_mw"].clip(lower=0)
    # Small margins inside the gate limits so the AC re-verification passes.
    opf.gen["max_p_mw"] = (opf.gen["max_p_mw"] - OPF_P_MARGIN_MW).clip(lower=opf.gen["min_p_mw"])
    opf.bus["min_vm_pu"] = opf.bus["min_vm_pu"] + OPF_V_MARGIN_PU
    opf.bus["max_vm_pu"] = opf.bus["max_vm_pu"] - OPF_V_MARGIN_PU
    opf.line["max_loading_percent"] = config.THERMAL_LIMIT_PCT - OPF_LOADING_MARGIN_PCT
    opf.trafo["max_loading_percent"] = config.THERMAL_LIMIT_PCT - OPF_LOADING_MARGIN_PCT
    opf.poly_cost = opf.poly_cost[opf.poly_cost.et != "load"]
    if shed_loads:
        max_frac = opf.load.served_frac if max_frac is None else max_frac
        q_frac = max_frac if q_frac is None else q_frac
        opf.load["controllable"] = opf.load.in_service
        opf.load["min_p_mw"] = 0.0
        opf.load["max_p_mw"] = opf.load.p_nominal * max_frac
        opf.load["p_mw"] = opf.load["max_p_mw"]
        if isinstance(q_frac, str):
            opf.load["q_mvar"] = opf.load.q_nominal * max_frac
            opf.load["min_q_mvar"] = np.minimum(0.0, opf.load["q_mvar"])
            opf.load["max_q_mvar"] = np.maximum(0.0, opf.load["q_mvar"])
        else:
            opf.load["q_mvar"] = opf.load.q_nominal * q_frac
            opf.load["min_q_mvar"] = opf.load["q_mvar"]
            opf.load["max_q_mvar"] = opf.load["q_mvar"]
        n = max(len(opf.bus), 1)
        for idx in opf.load.index[opf.load.in_service]:
            # Priority-weighted VOLL; a tiny deterministic tie-break (by bus) keeps
            # the shedding choice unique so the power-factor iteration converges.
            tie = 1.0 + 1e-3 * (n - int(opf.load.at[idx, "bus"])) / n
            voll = config.VOLL_PER_MWH * float(opf.load.at[idx, "priority"]) * tie
            pp.create_poly_cost(opf, idx, "load", cp1_eur_per_mw=-voll)
    else:
        opf.load["controllable"] = False
    return opf


def _solve(opf, dc: bool) -> bool:
    attempts = [{}] if dc else [{"init": "pf"}, {"init": "flat"}]
    for kw in attempts:
        try:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                if dc:
                    pp.rundcopp(opf)
                else:
                    pp.runopp(opf, calculate_voltage_angles=True, **kw)
            if opf.get("OPF_converged", False):
                return True
        except Exception:
            continue
    return False


def _apply(net, opf, shed_loads: bool, dc: bool) -> None:
    live_gen = opf.gen.in_service & opf.res_gen.p_mw.notna()
    net.gen.loc[live_gen, "p_setpoint"] = opf.res_gen.loc[live_gen, "p_mw"].clip(lower=0)
    if not dc:
        vm = opf.res_bus.vm_pu.reindex(net.gen.bus).values
        ok = live_gen.values & np.isfinite(vm)
        net.gen.loc[ok, "vm_pu"] = vm[ok]
    if shed_loads:
        for idx in net.load.index[net.load.in_service]:
            p = opf.res_load.at[idx, "p_mw"]
            if not np.isfinite(p):
                continue
            frac = float(np.clip(p / net.load.at[idx, "p_nominal"], 0.0, 1.0)) if net.load.at[idx, "p_nominal"] > 0 else 1.0
            frac = min(frac, float(net.load.at[idx, "served_frac"]))
            _set_load_frac(net, idx, frac)


def _set_load_frac(net, idx, frac: float) -> None:
    if frac < 1e-3:
        frac = 0.0
    net.load.at[idx, "served_frac"] = frac
    net.load.at[idx, "p_mw"] = frac * net.load.at[idx, "p_nominal"]
    net.load.at[idx, "q_mvar"] = frac * net.load.at[idx, "q_nominal"]
    net.load.at[idx, "in_service"] = frac > 0


def redispatch(net) -> bool:
    """Corrective generator redispatch with loads fixed (used by the gate)."""
    opf = _prepare_opf(net, shed_loads=False)
    if not _solve(opf, dc=False):
        return False
    _apply(net, opf, shed_loads=False, dc=False)
    return run_ac(net)


def emergency_control(net) -> dict:
    before_mw = float(net.load.loc[net.load.in_service, "p_mw"].sum())
    frac_before = net.load.served_frac.copy()
    converged = run_ac(net)
    if not _has_violations(violations(net, converged)):
        return _result(net, "none required", True, before_mw, frac_before)

    for dc, label in ((False, "AC-OPF minimum load shedding + redispatch (constant power factor)"),
                      (True, "DC-OPF load shedding + redispatch (AC re-verified)")):
        trial = copy.deepcopy(net)
        q_frac = "bounded"
        solved = None
        for it in range(1 if dc else 8):
            opf = _prepare_opf(trial, shed_loads=True, max_frac=frac_before, q_frac=q_frac)
            if not _solve(opf, dc=dc):
                break
            p_frac = (opf.res_load.p_mw.fillna(0) / trial.load.p_nominal.where(trial.load.p_nominal > 0, 1)).clip(0, 1)
            p_frac = p_frac.where(trial.load.in_service, 0.0)
            solved = opf
            if dc:
                break
            if not isinstance(q_frac, str) and float((p_frac - q_frac).abs().max()) < 0.01:
                break
            # Damped fixed-point update of the reactive demand (constant power factor).
            q_frac = p_frac if isinstance(q_frac, str) else 0.5 * (q_frac + p_frac)
        if solved is None:
            continue
        _apply(trial, solved, shed_loads=True, dc=dc)
        ok = run_ac(trial)
        if ok and not _has_violations(violations(trial, ok)):
            _copy_state(net, trial)
            return _result(net, label, True, before_mw, frac_before)

    # Fallback: sensitivity-guided shedding, every round AC-verified.
    trial = copy.deepcopy(net)
    for rounds in range(1, 81):
        ok = run_ac(trial)
        viol = violations(trial, ok)
        if ok and not _has_violations(viol):
            _copy_state(net, trial)
            return _result(net, f"sensitivity-guided shedding fallback ({rounds - 1} rounds, AC-verified)",
                           True, before_mw, frac_before)
        targets = _shedding_targets(trial, ok, viol)
        if not targets:
            break
        for idx, step in targets:
            _set_load_frac(trial, idx, max(0.0, float(trial.load.at[idx, "served_frac"]) - step))
    run_ac(trial)
    _copy_state(net, trial)
    return _result(net, "no violation-free operating point found (residual violations reported)", False,
                   before_mw, frac_before)


def _shedding_targets(net, converged: bool, viol: dict) -> list[tuple[int, float]]:
    import networkx as nx
    from backend.topology.graph import build_graph

    live = net.load.index[net.load.in_service & (net.load.served_frac > 0)]
    if not len(live):
        return []
    if not converged:
        return [(i, 0.1) for i in live]
    g = build_graph(net)
    buses = set()
    over = [int(k.split(":")[1]) for k in viol["voltage"] if net.res_bus.at[int(k.split(":")[1]), "vm_pu"] > 1.0]
    if over:
        # Overvoltage is corrected by lowering generator voltage setpoints, not by shedding.
        high = net.gen.in_service & (net.gen.vm_pu > 0.98)
        net.gen.loc[high, "vm_pu"] -= 0.005
    for k in list(viol["voltage"]) + list(viol["thermal"]):
        et, eid = k.split(":")
        eid = int(eid)
        if et == "bus":
            if eid not in over:
                buses.add(eid)
        else:
            row = net[et].loc[eid]
            buses |= {int(row.get("from_bus", row.get("hv_bus"))), int(row.get("to_bus", row.get("lv_bus")))}
    if viol["gen_p"] or viol["gen_q"]:
        for k in list(viol["gen_p"]) + list(viol["gen_q"]):
            buses.add(int(net.gen.at[int(k.split(":")[1]), "bus"]))
    near = set()
    for b in buses:
        if b in g:
            near |= set(nx.single_source_shortest_path_length(g, b, cutoff=2))
    chosen = [i for i in live if int(net.load.at[i, "bus"]) in near]
    if viol["gen_p"] and not chosen:
        chosen = list(live)
    if over and not buses and not viol["gen_p"] and not viol["gen_q"]:
        return [(chosen[0] if chosen else live[0], 0.0)]
    return [(i, 0.1) for i in (chosen or live)]


def _copy_state(dst, src) -> None:
    for table in ("gen", "load", "bus", "line", "trafo", "res_bus", "res_line", "res_trafo", "res_gen", "res_load"):
        dst[table] = src[table]
    dst["converged"] = src["converged"]


def _result(net, method, verified, before_mw, frac_before) -> dict:
    shed = []
    for idx in net.load.index:
        delta = float(frac_before[idx] - net.load.at[idx, "served_frac"])
        if delta > 1e-3:
            shed.append({
                "load_id": int(idx), "name": str(net.load.at[idx, "name"]), "bus": int(net.load.at[idx, "bus"]),
                "shed_mw": round(delta * float(net.load.at[idx, "p_nominal"]), 2),
                "served_frac": round(float(net.load.at[idx, "served_frac"]), 3),
            })
    after_mw = float(net.load.loc[net.load.in_service, "p_mw"].sum())
    return {"method": method, "verified": verified, "shed_mw": round(before_mw - after_mw, 2), "shed_loads": shed}
