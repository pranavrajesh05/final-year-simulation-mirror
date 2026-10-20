"""IEEE 57-bus network built from the PGLib-OPF case file.

pandapower's bundled ``case57`` is not used: its conversion assigns invented
kV levels and mis-oriented taps (Vmin 0.72 p.u. vs 0.936 p.u. reference).
Here the MATPOWER data is parsed directly, the healthy operating point is the
PYPOWER AC-OPF dispatch (matches the PGLib baseline objective), and the slack
unit is modelled as a generator so distributed slack keeps real setpoints.
"""

from __future__ import annotations

import copy
import logging
import re
import warnings
from functools import lru_cache

import numpy as np
import pandapower as pp

from backend import config
from backend.networks import reliability

logging.getLogger("pandapower").setLevel(logging.ERROR)


def parse_matpower(path=config.PGLIB_CASE) -> dict:
    text = open(path).read()

    def matrix(name):
        body = re.search(r"mpc\.%s\s*=\s*\[(.*?)\];" % name, text, re.S).group(1)
        rows, notes = [], []
        for raw in body.strip().splitlines():
            note = raw.split("%", 1)[1].strip() if "%" in raw else ""
            row = re.sub(r"%.*", "", raw).strip().rstrip(";")
            if row:
                rows.append([float(v) for v in row.split()])
                notes.append(note)
        return np.array(rows), notes

    bus, _ = matrix("bus")
    gen, fuels = matrix("gen")
    branch, _ = matrix("branch")
    gencost, _ = matrix("gencost")
    base_mva = float(re.search(r"mpc\.baseMVA\s*=\s*([\d.]+)", text).group(1))
    return {
        "version": "2", "baseMVA": base_mva, "bus": bus, "gen": gen,
        "branch": branch, "gencost": gencost, "fuel": fuels,
    }


def solve_reference_opf(ppc: dict) -> dict:
    from pypower.api import ppoption, runopf

    clean = {k: v for k, v in ppc.items() if k != "fuel"}
    return runopf(copy.deepcopy(clean), ppoption(VERBOSE=0, OUT_ALL=0))


def _from_ppc(ppc: dict):
    from pandapower.converter.pypower import from_ppc

    clean = {k: v for k, v in ppc.items() if k != "fuel"}
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        return from_ppc(copy.deepcopy(clean), f_hz=config.F_HZ, validate_conversion=False)


def _slack_as_generator(net, ppc: dict, fuels: list[str]) -> None:
    """Replace the ext_grid by an equivalent slack generator (same limits/cost)."""
    eg = net.ext_grid.iloc[0]
    gen_row = next(i for i, g in enumerate(ppc["gen"]) if int(g[0]) == int(eg.bus))
    g = ppc["gen"][gen_row]
    idx = pp.create_gen(
        net, bus=int(eg.bus), p_mw=float(g[1]), vm_pu=float(g[5]), slack=True,
        min_p_mw=float(g[9]), max_p_mw=float(g[8]), min_q_mvar=float(g[4]),
        max_q_mvar=float(g[3]), controllable=True, name=f"G{int(eg.bus)}",
    )
    cost_idx = net.poly_cost.index[net.poly_cost.et == "ext_grid"]
    net.poly_cost.loc[cost_idx, "et"] = "gen"
    net.poly_cost.loc[cost_idx, "element"] = idx
    net.ext_grid.drop(net.ext_grid.index, inplace=True)

    fuel_by_bus = {int(row[0]): fuels[i] for i, row in enumerate(ppc["gen"])}
    net.gen["fuel"] = [fuel_by_bus.get(int(b), "UNKNOWN") for b in net.gen.bus]
    net.gen = net.gen.sort_values("bus").reset_index(drop=False).rename(columns={"index": "_old"})
    remap = dict(zip(net.gen["_old"], net.gen.index))
    net.gen.drop(columns="_old", inplace=True)
    gen_costs = net.poly_cost.et == "gen"
    net.poly_cost.loc[gen_costs, "element"] = net.poly_cost.loc[gen_costs, "element"].map(remap)


def _annotate(net) -> None:
    net.bus["name"] = [f"B{int(b)}" for b in net.bus.index]
    net.line["name"] = [f"L{i}" for i in net.line.index]
    net.trafo["name"] = [f"T{i}" for i in net.trafo.index]
    net.gen["name"] = [f"G{int(b)}" for b in net.gen.bus]
    net.load["name"] = [f"LD{int(b)}" for b in net.load.bus]

    net.gen["slack"] = net.gen["slack"].astype(bool)
    net.gen["black_start"] = net.gen["fuel"].isin(config.BLACK_START_FUELS)
    net.gen["p_setpoint"] = net.gen["p_mw"]
    net.gen["max_p_nominal"] = net.gen["max_p_mw"]
    net.gen["reference_slack"] = net.gen["slack"]

    net.load["p_nominal"] = net.load["p_mw"]
    net.load["q_nominal"] = net.load["q_mvar"]
    net.load["served_frac"] = 1.0
    net.load["priority"] = 1.0

    base_mva = 100.0
    net.line["rate_mva"] = net.line["max_i_ka"] * net.bus.loc[net.line.from_bus, "vn_kv"].values * np.sqrt(3)
    net.line["max_i_ka_nominal"] = net.line["max_i_ka"]
    net.trafo["rate_mva"] = net.trafo["sn_mva"]
    net.trafo["sn_mva_nominal"] = net.trafo["sn_mva"]
    net["base_mva"] = base_mva


@lru_cache(maxsize=1)
def _template():
    ppc = parse_matpower()
    opf = solve_reference_opf(ppc)
    if not opf["success"]:
        raise RuntimeError("Reference AC-OPF did not converge for the PGLib case.")
    dispatched = copy.deepcopy(ppc)
    dispatched["gen"][:, 1] = opf["gen"][:, 1]
    dispatched["gen"][:, 2] = opf["gen"][:, 2]
    dispatched["gen"][:, 5] = opf["gen"][:, 5]

    net = _from_ppc(dispatched)
    _slack_as_generator(net, dispatched, ppc["fuel"])
    _annotate(net)
    reliability.annotate_network(net)
    net["reference_opf_cost"] = float(opf["f"])
    total_load = float(opf["bus"][:, 2].sum())
    net["loss_ratio"] = (float(opf["gen"][:, 1].sum()) - total_load) / total_load

    from backend.simulation.powerflow import run_ac

    if not run_ac(net):
        raise RuntimeError("Healthy IEEE-57 operating point did not converge.")
    net["healthy_line_p_mw"] = net.res_line.p_from_mw.abs().to_dict()
    net["healthy_trafo_p_mw"] = net.res_trafo.p_hv_mw.abs().to_dict()
    return net


def load_network(split_line: int | None = None):
    """Fresh copy of the healthy, OPF-dispatched IEEE-57 network.

    `split_line` applies the equivalence-preserving double-circuit augmentation
    to that line, so a KSEB parallel corridor can map onto a genuine parallel
    pair. The pi-equivalent is unchanged, so the base case is identical.
    """
    net = copy.deepcopy(_template())
    if split_line is not None:
        from backend.networks.double_circuit import split_line as _split
        _split(net, split_line)
    return net


def element_catalog(net) -> dict:
    def rows(df, cols):
        return [{"id": int(i), **{c: _py(r[c]) for c in cols}} for i, r in df.iterrows()]

    return {
        "buses": rows(net.bus, ["name", "vn_kv"]),
        "lines": rows(net.line, ["name", "from_bus", "to_bus", "rate_mva", "repair_h"]),
        "trafos": rows(net.trafo, ["name", "hv_bus", "lv_bus", "rate_mva", "repair_h"]),
        "gens": rows(net.gen, ["name", "bus", "fuel", "max_p_mw", "black_start", "repair_h", "start_h"]),
        "loads": rows(net.load, ["name", "bus", "p_nominal", "q_nominal", "priority"]),
    }


def _py(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v
