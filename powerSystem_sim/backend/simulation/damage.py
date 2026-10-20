"""Architecture block 5: from a contingency list to a quantified damaged grid state."""

from __future__ import annotations

import time

from backend.metrics.state import extract_state, public
from backend.networks.pglib import load_network
from backend.simulation.cascade import run_cascade
from backend.simulation.contingency import apply_contingencies
from backend.simulation.emergency import emergency_control
from backend.simulation.powerflow import run_ac


def simulate_damage(scenario: dict) -> dict:
    t0 = time.perf_counter()
    # A scenario may carry an equivalence-preserving double-circuit split so the
    # proxy corridor is a genuine parallel pair; rebuild it before damaging.
    augmentation = scenario.get("network_augmentation") or {}
    net = load_network(split_line=augmentation.get("split_line"))
    healthy = extract_state(net, run_ac(net))

    book = apply_contingencies(net, scenario)
    immediate = extract_state(net, run_ac(net))
    cascade = run_cascade(net, book)
    after_cascade = extract_state(net, run_ac(net))
    emergency = emergency_control(net)
    damaged = extract_state(net, run_ac(net))

    return {
        "scenario": scenario,
        "net": net,
        "book": book,
        "healthy_state": healthy,
        "immediate_state": immediate,
        "cascade_events": cascade,
        "post_cascade_state": after_cascade,
        "emergency": emergency,
        "damaged_state": damaged,
        "runtime_s": round(time.perf_counter() - t0, 3),
    }


def summary(result: dict) -> dict:
    return {
        "scenario": result["scenario"],
        "healthy_state": public(result["healthy_state"]),
        "immediate_state": public(result["immediate_state"]),
        "cascade_events": result["cascade_events"],
        "post_cascade_state": public(result["post_cascade_state"]),
        "emergency": result["emergency"],
        "damaged_state": public(result["damaged_state"]),
        "components": sorted(result["book"].values(), key=lambda e: (e["state"], e["key"])),
        "runtime_s": result["runtime_s"],
    }
