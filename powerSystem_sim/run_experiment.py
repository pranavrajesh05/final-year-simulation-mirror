"""Research experiment: proposed strategy vs baselines across scenarios A-F.

Usage:
    .venv/bin/python powerSystem_sim/run_experiment.py

Reproduces the full pipeline for IEEE-57 and prints a comparison table.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.networks import network_loader, network_registry
from backend.reporting import restoration_report
from backend.restoration import baseline_strategies, restoration_engine
from backend.simulation import simulate
from backend.simulation.contingency import apply_contingency

SCENARIOS = {
    # Line ids are the highest-loaded branches after thermal normalization;
    # gen ids are the largest generators (see backend/config.py).
    "A_single_line": [{"element_type": "line", "element_id": 7}],
    "B_trafo": [{"element_type": "trafo", "element_id": 0}],
    "C_generator": [{"element_type": "gen", "element_id": 5}],
    "D_multi_line": [
        {"element_type": "line", "element_id": 7},
        {"element_type": "line", "element_id": 14},
        {"element_type": "line", "element_id": 0},
    ],
    "E_mixed": [
        {"element_type": "line", "element_id": 7},
        {"element_type": "trafo", "element_id": 0},
        {"element_type": "gen", "element_id": 3},
    ],
    "F_severe": [
        {"element_type": "line", "element_id": 7},
        {"element_type": "line", "element_id": 14},
        {"element_type": "line", "element_id": 0},
        {"element_type": "line", "element_id": 1},
        {"element_type": "line", "element_id": 16},
        {"element_type": "gen", "element_id": 3},
    ],
}


def run() -> None:
    network_id = network_registry.PRIMARY_NETWORK
    base = network_loader.load_network(network_id)
    results_all = {}

    print(f"{'scenario':<14} {'state_class':<18} {'served%':>7} "
          f"{'prop_steps':>10} {'rand_steps':>10} {'fixed_steps':>11} {'final_served':>12}")
    print("-" * 90)

    for scenario, outages in SCENARIOS.items():
        net = network_loader.load_network(network_id)
        healthy = simulate.simulate_state(net)

        apply_contingency(net, outages)
        post = simulate.simulate_state(net)

        plan = restoration_engine.run_restoration(net, opf_verify=True)
        random_res = baseline_strategies.run_baseline(net, "random")
        fixed_res = baseline_strategies.run_baseline(net, "fixed")

        results_all[scenario] = {
            "healthy": healthy,
            "post": post,
            "plan": plan,
            "random": random_res,
            "fixed": fixed_res,
        }

        print(
            f"{scenario:<14} {post['state_class']:<18} {post['load_served_pct']:>6.1f}%"
            f"{len(plan['steps']):>10} {len(random_res['steps']):>10} "
            f"{len(fixed_res['steps']):>11} {plan['final_state']['load_served_pct']:>11.1f}%"
        )

    # Write one consolidated markdown report per scenario.
    for scenario, data in results_all.items():
        comparison = {
            "proposed": {"steps": data["plan"]["steps"],
                         "final_state": data["plan"]["final_state"]},
            "random": {"steps": data["random"]["steps"],
                       "final_state": data["random"]["final_state"]},
            "fixed": {"steps": data["fixed"]["steps"],
                      "final_state": data["fixed"]["final_state"]},
        }
        restoration_report.write_report(
            network_id, scenario, SCENARIOS[scenario], data["healthy"], data["post"],
            data["plan"], comparison,
        )

    print(f"\nWrote reports to backend/reports/")


if __name__ == "__main__":
    run()
