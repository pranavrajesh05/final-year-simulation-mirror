"""Scoring of restoration candidates."""

from __future__ import annotations

from backend import config


def score_candidate(before: dict, after: dict) -> dict:
    """Compute a normalized score and return its breakdown.

    score = W_LOAD * load_recovery + W_BUS * bus_recovery
            + W_THERMAL * thermal_relief + W_VOLTAGE * voltage_relief
            - W_OVERLOAD * overload_worsening

    Recovery terms are the *improvement* (served load / energized buses) over
    the pre-restoration state. Relief terms reward reducing overloads and
    voltage stress (so relieving an overloaded-but-energized network scores
    positively). Worsening terms penalize making things worse.
    """

    load_recovery = max(0.0, after["load_served_pct"] - before["load_served_pct"]) / 100.0
    bus_recovery = max(0.0, after["energized_bus_pct"] - before["energized_bus_pct"]) / 100.0

    thermal_relief = max(0, before["thermal_violations"] - after["thermal_violations"])
    voltage_relief = max(0, before["voltage_violations"] - after["voltage_violations"])
    overload_worsening = max(0, after["thermal_violations"] - before["thermal_violations"])

    score = (
        config.W_LOAD * load_recovery
        + config.W_BUS * bus_recovery
        + config.W_THERMAL * thermal_relief
        + config.W_VOLTAGE * voltage_relief
        - config.W_OVERLOAD * overload_worsening
    )

    return {
        "score": score,
        "load_recovery_pct": load_recovery * 100.0,
        "bus_recovery_pct": bus_recovery * 100.0,
        "thermal_relief": thermal_relief,
        "voltage_relief": voltage_relief,
        "overload_worsening": overload_worsening,
    }
