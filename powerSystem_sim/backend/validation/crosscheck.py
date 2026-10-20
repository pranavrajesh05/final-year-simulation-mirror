"""Validation of the electrical model against independent references.

V1  base case: pandapower vs PYPOWER power flow on the PGLib case
V2  AC-OPF objective vs the published PGLib-OPF baseline (PowerModels.jl)
V3  N-1 sweep (all 80 branches) at the OPF operating point: pandapower vs PYPOWER
V4  PFΔ (NeurIPS 2025) N-1 / N-2 samples: pandapower and PYPOWER re-solve each
    instance and are compared with the published PowerModels solution
"""

from __future__ import annotations

import copy
import json
import re
import time
import warnings
from pathlib import Path

import numpy as np
import pandapower as pp

from backend import config
from backend.networks.pglib import _from_ppc, parse_matpower, solve_reference_opf

PFDELTA_DIR = config.DATA_DIR / "external" / "pfdelta" / "case57"


def _pypower_pf(ppc):
    from pypower.api import ppoption, runpf

    clean = {k: v for k, v in ppc.items() if k not in ("fuel", "gen_ids")}
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        r, ok = runpf(copy.deepcopy(clean), ppoption(VERBOSE=0, OUT_ALL=0))
    return r, bool(ok)


def _branch_element_map(net, ppc) -> list[tuple[str, int]]:
    """Map MATPOWER branch order -> (pandapower table, index) using an all-in-service conversion."""
    pools: dict[tuple[int, int], list[tuple[str, int]]] = {}
    for idx, r in net.line.iterrows():
        pools.setdefault(tuple(sorted((int(r.from_bus), int(r.to_bus)))), []).append(("line", int(idx)))
    for idx, r in net.trafo.iterrows():
        pools.setdefault(tuple(sorted((int(r.hv_bus), int(r.lv_bus)))), []).append(("trafo", int(idx)))
    used: dict[tuple[int, int], int] = {}
    mapping = []
    for row in ppc["branch"]:
        pair = tuple(sorted((int(row[0]), int(row[1]))))
        k = used.get(pair, 0)
        mapping.append(pools[pair][k])
        used[pair] = k + 1
    return mapping


def _pandapower_pf(ppc):
    """Convert with every element in service (pandapower's converter mis-assigns
    transformer data when out-of-service branches are present), then switch
    elements out by status, as the simulator does."""
    full = {k: copy.deepcopy(v) for k, v in ppc.items() if k != "gen_ids"}
    full["branch"][:, 10] = 1
    full["gen"][:, 7] = 1
    gen_buses = set(full["gen"][:, 0].astype(int))
    for b in full["bus"]:
        if int(b[0]) in gen_buses and b[1] == 1:
            b[1] = 2  # keep units as generators in the conversion; status applied below
    net = _from_ppc(full)
    for i, (table, idx) in enumerate(_branch_element_map(net, full)):
        net[table].at[idx, "in_service"] = bool(ppc["branch"][i, 10])
    for i, row in enumerate(ppc["gen"]):
        bus = int(row[0])
        if int(ppc["bus"][ppc["bus"][:, 0] == bus][0, 1]) == 3:
            net.ext_grid.loc[net.ext_grid.bus == bus, "vm_pu"] = row[5]
            continue
        sel = net.gen.index[net.gen.bus == bus]
        if len(sel):
            net.gen.at[sel[0], "in_service"] = bool(row[7])
        sg = net.sgen.index[net.sgen.bus == bus] if len(net.sgen) else []
        for k in sg:
            net.sgen.at[k, "in_service"] = bool(row[7])
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            pp.runpp(net, calculate_voltage_angles=True, init="dc", max_iteration=50)
        return net, bool(net.converged)
    except Exception:
        return net, False


def _compare(net, vm_ref, va_ref_deg, bus_ids):
    vm = net.res_bus.vm_pu.reindex(bus_ids).values
    va = net.res_bus.va_degree.reindex(bus_ids).values
    ok = np.isfinite(vm) & np.isfinite(vm_ref)
    return float(np.max(np.abs(vm[ok] - vm_ref[ok]))), float(np.max(np.abs(va[ok] - va_ref_deg[ok])))


def v1_base_case() -> dict:
    ppc = parse_matpower()
    r, ok_py = _pypower_pf(ppc)
    net, ok_pp = _pandapower_pf(ppc)
    dvm, dva = _compare(net, r["bus"][:, 7], r["bus"][:, 8], r["bus"][:, 0].astype(int))
    return {"name": "Base case power flow: pandapower vs PYPOWER (PGLib case57)",
            "pypower_converged": ok_py, "pandapower_converged": ok_pp,
            "max_abs_dvm_pu": dvm, "max_abs_dva_deg": dva, "threshold_dvm_pu": 1e-4,
            "passed": ok_py and ok_pp and dvm < 1e-4}


def published_ac_objective() -> float:
    for line in config.PGLIB_BASELINE.read_text().splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 5 and cells[1] == config.PGLIB_CASE_NAME:
            return float(cells[5])
    raise ValueError("case not found in PGLib BASELINE.md")


def v2_opf_objective() -> dict:
    ref = published_ac_objective()
    opf = solve_reference_opf(parse_matpower())
    rel = abs(opf["f"] - ref) / ref
    vm = opf["bus"][:, 7]
    return {"name": "AC-OPF objective vs published PGLib-OPF baseline (PowerModels.jl, TYP)",
            "published_usd_per_h": ref, "computed_usd_per_h": round(float(opf["f"]), 2),
            "relative_error": rel, "threshold": 1e-3, "opf_vmin_pu": float(vm.min()), "opf_vmax_pu": float(vm.max()),
            "passed": bool(opf["success"]) and rel < 1e-3}


def v3_n1_sweep() -> dict:
    ppc = parse_matpower()
    opf = solve_reference_opf(ppc)
    base = copy.deepcopy(ppc)
    base["gen"][:, 1], base["gen"][:, 2], base["gen"][:, 5] = opf["gen"][:, 1], opf["gen"][:, 2], opf["gen"][:, 5]
    rows, agree, both, dvms = [], 0, 0, []
    for i in range(len(base["branch"])):
        case = copy.deepcopy(base)
        case["branch"][i, 10] = 0
        r, ok_py = _pypower_pf(case)
        net, ok_pp = _pandapower_pf(case)
        dvm = None
        if ok_py and ok_pp:
            both += 1
            dvm, _ = _compare(net, r["bus"][:, 7], r["bus"][:, 8], r["bus"][:, 0].astype(int))
            dvms.append(dvm)
        if ok_py == ok_pp:
            agree += 1
        rows.append({"branch": i + 1, "from": int(case["branch"][i, 0]), "to": int(case["branch"][i, 1]),
                     "pypower_converged": ok_py, "pandapower_converged": ok_pp, "max_abs_dvm_pu": dvm})
    return {"name": "N-1 branch outage sweep at the OPF operating point: pandapower vs PYPOWER",
            "cases": len(rows), "convergence_agreement": agree, "both_converged": both,
            "max_abs_dvm_pu": max(dvms) if dvms else None, "mean_abs_dvm_pu": float(np.mean(dvms)) if dvms else None,
            "convergence_disagreements": [r for r in rows if r["pypower_converged"] != r["pandapower_converged"]],
            "passed": bool(dvms) and max(dvms) < 1e-4, "rows": rows}


def pfdelta_to_ppc(network: dict) -> dict:
    base = float(network["baseMVA"])
    buses = sorted(network["bus"].values(), key=lambda b: b["bus_i"])
    pd_ = {b["bus_i"]: [0.0, 0.0] for b in buses}
    for load in network.get("load", {}).values():
        if load["status"]:
            pd_[load["load_bus"]][0] += load["pd"] * base
            pd_[load["load_bus"]][1] += load["qd"] * base
    sh = {b["bus_i"]: [0.0, 0.0] for b in buses}
    for s in network.get("shunt", {}).values():
        if s["status"]:
            sh[s["shunt_bus"]][0] += s["gs"] * base
            sh[s["shunt_bus"]][1] += s["bs"] * base
    bus = np.array([[b["bus_i"], b["bus_type"], *pd_[b["bus_i"]], *sh[b["bus_i"]], b["area"], b["vm"],
                     np.degrees(b["va"]), b["base_kv"], b["zone"], b["vmax"], b["vmin"]] for b in buses])
    gens = sorted(network["gen"].values(), key=lambda g: g["index"])
    gen = np.array([[g["gen_bus"], g["pg"] * base, g["qg"] * base, g["qmax"] * base, g["qmin"] * base, g["vg"],
                     g["mbase"], g["gen_status"], g["pmax"] * base, g["pmin"] * base] for g in gens])
    branches = sorted(network["branch"].values(), key=lambda b: b["index"])
    branch = np.array([[b["f_bus"], b["t_bus"], b["br_r"], b["br_x"], b["b_fr"] + b["b_to"], b["rate_a"] * base,
                        b["rate_b"] * base, b["rate_c"] * base, b["tap"] if b["transformer"] else 0.0,
                        np.degrees(b["shift"]), b["br_status"], np.degrees(b["angmin"]), np.degrees(b["angmax"])]
                       for b in branches])
    gencost = np.array([[2, 0, 0, 3, 0, g["cost"][0] if g["cost"] else 0, 0] for g in gens])
    return {"version": "2", "baseMVA": base, "bus": bus, "gen": gen, "branch": branch, "gencost": gencost,
            "gen_ids": [str(g["index"]) for g in gens]}


def _fix_setpoints_from_solution(ppc: dict, sol: dict) -> None:
    """A power flow is defined by PV setpoints (Vm, Pg) and loads. PFΔ instances
    are solved from generated operating points, so the setpoints are taken from
    the published solution; PQ-bus voltages, angles and slack injections are then
    independent quantities to compare."""
    base = ppc["baseMVA"]
    for gid, row in zip(ppc["gen_ids"], ppc["gen"]):
        g = sol["gen"].get(gid)
        if g is None or row[7] == 0:
            row[1] = 0.0
            continue
        row[1] = g["pg"] * base
        row[5] = sol["bus"][str(int(row[0]))]["vm"]
    live_gen_bus = {int(r[0]) for r in ppc["gen"] if r[7] > 0}
    for b in ppc["bus"]:
        if b[1] == 2 and int(b[0]) not in live_gen_bus:
            b[1] = 1


def v4_pfdelta(max_per_type: int = 100) -> dict:
    if not PFDELTA_DIR.exists():
        return {"name": "PFΔ cross-check", "available": False, "passed": None,
                "note": "PFΔ samples not found; run scripts/fetch_data.py"}
    out = {"name": "PFΔ (NeurIPS 2025) N-1 / N-2 instances re-solved and compared with published solutions",
           "available": True, "by_type": {}}
    all_ok = True
    for ctype in ("n-1", "n-2"):
        files = sorted((PFDELTA_DIR / ctype / "raw").glob("sample_*.json"))[:max_per_type]
        stats = {"samples": 0, "pandapower_converged": 0, "pypower_converged": 0, "nonconverged": [],
                 "dvm_pp": [], "dva_pp": [], "dvm_py": [], "outage_mix": {"branch": 0, "gen": 0}}
        for f in files:
            data = json.loads(f.read_text())
            ref = data["solution"]["solution"]["bus"]
            ppc = pfdelta_to_ppc(data["network"])
            _fix_setpoints_from_solution(ppc, data["solution"]["solution"])
            bus_ids = ppc["bus"][:, 0].astype(int)
            vm_ref = np.array([ref[str(b)]["vm"] for b in bus_ids])
            va_ref = np.degrees([ref[str(b)]["va"] for b in bus_ids])
            va_ref = va_ref - va_ref[ppc["bus"][:, 1] == 3][0]
            stats["samples"] += 1
            stats["outage_mix"]["branch"] += int((ppc["branch"][:, 10] == 0).sum())
            stats["outage_mix"]["gen"] += int((ppc["gen"][:, 7] == 0).sum())
            net, ok_pp = _pandapower_pf(ppc)
            if ok_pp:
                stats["pandapower_converged"] += 1
                dvm, dva = _compare(net, vm_ref, va_ref, bus_ids)
                stats["dvm_pp"].append(dvm)
                stats["dva_pp"].append(dva)
            r, ok_py = _pypower_pf(ppc)
            if not ok_pp:
                stats["nonconverged"].append({"sample": f.name, "pypower_converged": ok_py,
                                              "published_vmin_pu": round(float(vm_ref.min()), 3)})
            if ok_py:
                stats["pypower_converged"] += 1
                stats["dvm_py"].append(float(np.max(np.abs(r["bus"][:, 7] - vm_ref))))
        summary = {
            "samples": stats["samples"], "outages_in_samples": stats["outage_mix"],
            "pandapower_converged": stats["pandapower_converged"], "pypower_converged": stats["pypower_converged"],
            "pandapower_max_abs_dvm_pu": max(stats["dvm_pp"]) if stats["dvm_pp"] else None,
            "pandapower_mean_abs_dvm_pu": float(np.mean(stats["dvm_pp"])) if stats["dvm_pp"] else None,
            "pandapower_p95_abs_dvm_pu": float(np.percentile(stats["dvm_pp"], 95)) if stats["dvm_pp"] else None,
            "pandapower_max_abs_dva_deg": max(stats["dva_pp"]) if stats["dva_pp"] else None,
            "pypower_max_abs_dvm_pu": max(stats["dvm_py"]) if stats["dvm_py"] else None,
        }
        within = sum(1 for v in stats["dvm_pp"] if v < 1e-3)
        summary["pandapower_within_1e-3_pu"] = within
        summary["nonconverged"] = stats["nonconverged"]
        # Newton-Raphson may not converge on PFΔ's deliberately near-collapse instances;
        # accepted only if the independent PYPOWER Newton-Raphson also fails there.
        confirmed = all(not n["pypower_converged"] for n in stats["nonconverged"])
        all_ok &= stats["samples"] > 0 and within == len(stats["dvm_pp"]) and confirmed
        out["by_type"][ctype] = summary
    out["passed"] = all_ok
    return out


def v5_double_circuit_equivalence(tol: float = 1e-9) -> dict:
    """Every double-circuit split leaves the base-case power flow unchanged.

    Splitting line k into two parallel circuits of 2Z and B/2 preserves the
    branch pi-equivalent exactly, so bus voltages, angles and all other branch
    flows must be identical. This is what licenses using the augmented network
    while still citing the published IEEE-57 results.
    """
    import numpy as np

    from backend.networks.pglib import load_network
    from backend.simulation.powerflow import run_ac

    base = load_network()
    if not run_ac(base):
        return {"name": "Double-circuit split preserves the base case", "passed": False,
                "error": "base case did not converge"}

    worst = {"dvm_pu": 0.0, "dva_deg": 0.0, "dp_mw": 0.0}
    worst_line = None
    checked = 0
    failures = []

    for line_id in list(base.line.index):
        aug = load_network(split_line=int(line_id))
        if not run_ac(aug):
            failures.append({"line": int(line_id), "reason": "augmented case did not converge"})
            continue
        checked += 1
        dvm = float(np.abs(base.res_bus.vm_pu.values - aug.res_bus.vm_pu.values).max())
        dva = float(np.abs(base.res_bus.va_degree.values - aug.res_bus.va_degree.values).max())
        others = [i for i in base.line.index if i != line_id]
        dp = float(np.abs(base.res_line.p_from_mw[others].values
                          - aug.res_line.p_from_mw[others].values).max())
        # The two circuits must also split the original flow evenly and sum to it.
        orig = float(base.res_line.p_from_mw[line_id])
        pair = float(aug.res_line.p_from_mw[line_id]) + float(aug.res_line.p_from_mw[len(base.line)])
        dsum = abs(orig - pair)
        if max(dvm, dva, dp, dsum) > tol:
            failures.append({"line": int(line_id), "dvm_pu": dvm, "dva_deg": dva,
                             "dp_mw": dp, "dflow_sum_mw": dsum})
        if dvm > worst["dvm_pu"]:
            worst = {"dvm_pu": dvm, "dva_deg": dva, "dp_mw": dp}
            worst_line = int(line_id)

    return {
        "name": "Double-circuit split preserves the base case (pi-equivalent augmentation)",
        "lines_checked": checked,
        "max_abs_dvm_pu": worst["dvm_pu"],
        "max_abs_dva_deg": worst["dva_deg"],
        "max_abs_dp_mw_other_branches": worst["dp_mw"],
        "worst_line": worst_line,
        "tolerance": tol,
        "failures": failures,
        "passed": not failures and checked > 0,
    }


def run_all(pfdelta_samples: int = 100) -> dict:
    t = time.time()
    report = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"),
              "checks": {"V1": v1_base_case(), "V2": v2_opf_objective(), "V3": v3_n1_sweep(),
                         "V4": v4_pfdelta(pfdelta_samples),
                         "V5": v5_double_circuit_equivalence()}}
    report["runtime_s"] = round(time.time() - t, 1)
    # A check with passed=None did not run (missing data). It is not a failure,
    # but it must not be reported as a pass either.
    report["unavailable"] = [k for k, c in report["checks"].items() if c.get("passed") is None]
    report["failed"] = [k for k, c in report["checks"].items() if c.get("passed") is False]
    report["all_passed"] = not report["failed"] and not report["unavailable"]
    config.VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    (config.VALIDATION_DIR / "validation_report.json").write_text(json.dumps(report, indent=2, default=float))
    return report
