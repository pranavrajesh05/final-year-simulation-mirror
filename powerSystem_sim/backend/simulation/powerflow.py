"""AC power flow with per-island references and proportional generator response.

Each island needs its own angle reference to be solvable. Islands containing
an online unit with active-power capability get one (the original system
slack if present, otherwise the largest unit); islands without such a unit
are de-energized.

Island balance: starting from the OPF dispatch setpoints, the island's
power imbalance (served load x (1 + healthy loss ratio) - generation) is
shared by its online units in proportion to Pmax and clipped to their limits
(a governor-droop style response). The island reference absorbs the residual
(actual losses). Generator limit violations are then caught by the gate.
"""

from __future__ import annotations

import logging
import warnings

import numpy as np
import pandapower as pp

from backend.topology.graph import islands

logging.getLogger("pandapower").setLevel(logging.ERROR)


def assign_references(net) -> list[dict]:
    net.gen["slack"] = False
    bus_live = net.bus.loc[net.gen.bus, "in_service"].values
    online = (net.gen.in_service & (net.gen.max_p_mw > 0)).values & bus_live
    loss_ratio = float(net.get("loss_ratio", 0.0))
    load_live = net.load.in_service.values & net.bus.loc[net.load.bus, "in_service"].values
    report = []
    for comp in islands(net):
        in_comp = net.gen.bus.isin(comp).values
        units = net.gen.index[online & in_comp]
        if len(units) == 0:
            report.append({"buses": sorted(comp), "reference": None})
            continue
        preferred = [u for u in units if net.gen.at[u, "reference_slack"]]
        ref = preferred[0] if preferred else net.gen.loc[units, "max_p_mw"].idxmax()
        net.gen.at[ref, "slack"] = True
        _balance_island(net, units, load_live & net.load.bus.isin(comp).values, loss_ratio)
        report.append({"buses": sorted(comp), "reference": int(ref)})
    return report


def _balance_island(net, units, load_mask, loss_ratio: float) -> None:
    demand = float(net.load.loc[load_mask, "p_mw"].sum()) * (1.0 + loss_ratio)
    pmin = net.gen.loc[units, "min_p_mw"].clip(lower=0).values
    pmax = net.gen.loc[units, "max_p_mw"].values
    p = np.clip(net.gen.loc[units, "p_setpoint"].values, pmin, pmax)
    weights = pmax / pmax.sum()
    for _ in range(len(units) + 1):
        gap = demand - p.sum()
        if abs(gap) < 1e-6:
            break
        free = (p < pmax - 1e-9) if gap > 0 else (p > pmin + 1e-9)
        if not free.any():
            break
        share = np.where(free, weights, 0.0)
        p = np.clip(p + gap * share / share.sum(), pmin, pmax)
    net.gen.loc[units, "p_mw"] = p


def run_ac(net, enforce_q_lims: bool = True) -> bool:
    assign_references(net)
    if not net.gen.slack.any():
        _clear_results(net)
        return False
    for attempt in ({"init": "auto"}, {"init": "flat"}):
        try:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                pp.runpp(
                    net, algorithm="nr", max_iteration=40, calculate_voltage_angles=True,
                    enforce_q_lims=enforce_q_lims, **attempt,
                )
            if net.converged:
                return True
        except Exception:
            continue
    _clear_results(net)
    return False


def _clear_results(net) -> None:
    net["converged"] = False
    for table in ("res_bus", "res_line", "res_trafo", "res_gen", "res_load"):
        if table in net and len(net[table]):
            net[table].loc[:, :] = np.nan
