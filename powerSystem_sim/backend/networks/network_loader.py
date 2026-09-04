"""Load a benchmark network and validate its healthy base case."""

from __future__ import annotations

import copy

import pandapower as pp

from backend import config
from backend.networks.network_registry import get_factory
from backend.simulation.power_flow import run_power_flow


def load_network(network_id: str) -> pp.pandapowerNet:
    net = get_factory(network_id)()
    if config.NORMALIZE_THERMAL_RATINGS:
        normalize_thermal_ratings(net)
    return net


def normalize_thermal_ratings(net: pp.pandapowerNet) -> None:
    """Rescale branch thermal ratings so the base-case peak loading is
    meaningful (see config.BASE_PEAK_LOADING_PCT).

    Uses a single global rating per element type so that the real, computed
    relative flow distribution is preserved: the most-loaded branch lands at
    BASE_PEAK_LOADING_PCT and all others land proportionally lower.
    """
    probe = copy.deepcopy(net)
    run_power_flow(probe)

    target = config.BASE_PEAK_LOADING_PCT

    if len(probe.line) and "i_ka" in probe.res_line:
        currents = probe.res_line.i_ka.fillna(0.0)
        peak = float(currents.max())
        if peak > 0:
            net.line["max_i_ka"] = peak / (target / 100.0)

    if len(probe.trafo) and "i_ka" in probe.res_trafo:
        currents = probe.res_trafo.i_ka.fillna(0.0)
        peak = float(currents.max())
        if peak > 0:
            net.trafo["max_i_ka"] = peak / (target / 100.0)


def validate_base_case(net: pp.pandapowerNet) -> bool:
    probe = copy.deepcopy(net)
    return run_power_flow(probe)


def element_catalog(net: pp.pandapowerNet) -> dict:
    def _ids(table, cols):
        if table is None or len(table) == 0:
            return []
        return table[list(cols)].reset_index().to_dict(orient="records")

    return {
        "buses": _ids(net.bus, ["name", "vn_kv"]),
        "lines": _ids(net.line, ["from_bus", "to_bus"]),
        "trafos": _ids(net.trafo, ["hv_bus", "lv_bus"]),
        "gens": _ids(net.gen, ["bus", "p_mw"]),
        "loads": _ids(net.load, ["bus", "p_mw"]),
        "ext_grids": _ids(net.ext_grid, ["bus"]),
    }
