"""Metric extraction and system-state classification."""

from __future__ import annotations

import math

import pandas as pd

from backend import config


def _finite_or_none(value) -> float | None:
    """Coerce non-finite floats to None so payloads stay JSON-compliant."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def extract_state(net, converged: bool) -> dict:
    """Extract the full electrical + topological state of one network."""
    total_load_mw = float(net.load.p_mw.sum())
    n_buses = int(len(net.bus))

    if not converged:
        return {
            "converged": False,
            "load_served_pct": 0.0,
            "unsupplied_load_mw": total_load_mw,
            "energized_buses": -1,
            "energized_bus_pct": 0.0,
            "vmin_pu": None,
            "vmax_pu": None,
            "max_line_loading_pct": None,
            "max_trafo_loading_pct": None,
            "voltage_violations": -1,
            "thermal_violations": -1,
            "total_load_mw": total_load_mw,
            "active_gens": int(net.gen.in_service.sum()) if len(net.gen) else 0,
        }

    vm = net.res_bus.vm_pu.dropna()
    served_mw = float(net.load.loc[net.load.in_service, "p_mw"].sum())

    line_loading = net.res_line.loc[net.line.in_service, "loading_percent"].dropna()
    trafo_loading = (
        net.res_trafo.loc[net.trafo.in_service, "loading_percent"].dropna()
        if len(net.trafo)
        else pd.Series(dtype=float)
    )

    # Energized buses: those with a finite solved voltage.
    energized = int(net.res_bus.vm_pu.notna().sum())

    thermal_violations = int((line_loading > config.MAX_LOADING_PCT).sum())
    if len(trafo_loading):
        thermal_violations += int((trafo_loading > config.MAX_LOADING_PCT).sum())

    return {
        "converged": True,
        "load_served_pct": 100.0 * served_mw / total_load_mw if total_load_mw else 100.0,
        "unsupplied_load_mw": total_load_mw - served_mw,
        "energized_buses": energized,
        "energized_bus_pct": 100.0 * energized / n_buses if n_buses else 100.0,
        "vmin_pu": _finite_or_none(vm.min()) if len(vm) else None,
        "vmax_pu": _finite_or_none(vm.max()) if len(vm) else None,
        "max_line_loading_pct": _finite_or_none(line_loading.max()) if len(line_loading) else None,
        "max_trafo_loading_pct": _finite_or_none(trafo_loading.max()) if len(trafo_loading) else None,
        "voltage_violations": int(((vm < config.VMIN_PU) | (vm > config.VMAX_PU)).sum()),
        "thermal_violations": thermal_violations,
        "total_load_mw": total_load_mw,
        "active_gens": int(net.gen.in_service.sum()) if len(net.gen) else 0,
    }


def classify_state(state: dict) -> str:
    """Classify the system state using documented thresholds.

    Thermal overloads are the hard electrical-safety signal; voltage is
    reported but treated as a soft quality metric (IEEE-57 has an inherent
    low-voltage zone in its shipped base case).
    """
    if not state["converged"]:
        if state["load_served_pct"] >= config.RESTORATION_TARGET_SERVED_PCT:
            return "SEVERE FAILURE"
        return _classify_served(state["load_served_pct"])

    if state["thermal_violations"] == 0:
        first = config.CLASSIFICATION_RULES[0]
        if (
            state["load_served_pct"] >= first["min_served_pct"]
            and state["energized_bus_pct"] >= first["min_energized_bus_pct"]
        ):
            return "NORMAL"

    return _classify_served(state["load_served_pct"])


def _classify_served(served_pct: float) -> str:
    for rule in config.CLASSIFICATION_RULES[1:]:
        if served_pct >= rule["min_served_pct"]:
            return rule["state"]
    return "SEVERE FAILURE"
