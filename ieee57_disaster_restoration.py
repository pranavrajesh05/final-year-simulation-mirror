"""IEEE-57 AC power-flow restoration prototype.

The Hurricane Maria / NASA Black Marble profile is used only as a real-world
outage-and-recovery reference. It is NOT a geographic mapping of Maria onto
IEEE-57 components. The IEEE-57 line outages are selected reproducibly from
base-case loading, then restored one at a time with AC power flow evaluated
after every action.
"""

from __future__ import annotations

import argparse
import copy
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pandapower as pp
import pandapower.networks as pn


ROOT = Path(__file__).resolve().parent


def run_power_flow(net: pp.pandapowerNet) -> bool:
    """Run AC power flow and return a safe convergence flag."""
    try:
        pp.runpp(net, algorithm="nr", init="auto", max_iteration=50)
        return bool(net.converged)
    except Exception:
        return False


def metrics(net: pp.pandapowerNet, converged: bool) -> dict:
    """Extract clearly defined electrical metrics from one network state."""
    total_load_mw = float(net.load.p_mw.sum())
    if not converged:
        return {
            "converged": False,
            "vmin_pu": float("nan"),
            "vmax_pu": float("nan"),
            "max_line_loading_pct": float("nan"),
            "voltage_violations": -1,
            "thermal_violations": -1,
            "load_served_pct": 0.0,
            "total_load_mw": total_load_mw,
        }

    vm = net.res_bus.vm_pu.dropna()
    active_lines = net.line.index[net.line.in_service]
    line_loading = net.res_line.loc[active_lines, "loading_percent"].dropna()
    active_load_mw = float(net.load.loc[net.load.in_service, "p_mw"].sum())
    return {
        "converged": True,
        "vmin_pu": float(vm.min()),
        "vmax_pu": float(vm.max()),
        "max_line_loading_pct": float(line_loading.max()),
        "voltage_violations": int(((vm < 0.95) | (vm > 1.05)).sum()),
        "thermal_violations": int((line_loading > 100.0).sum()),
        # All benchmark loads remain connected; this is demand represented in
        # the solved AC model, not a claim of customer-level service data.
        "load_served_pct": 100.0 * active_load_mw / total_load_mw,
        "total_load_mw": total_load_mw,
    }


def select_outages(net: pp.pandapowerNet, count: int = 3) -> list[int]:
    """Pick a reproducible, electrically meaningful contingency set.

    The most highly loaded *non-bridge* branches are used. Excluding graph
    bridges preserves a connected benchmark, giving a stable first prototype
    rather than manufacturing a whole-system blackout.
    """
    baseline = copy.deepcopy(net)
    if not run_power_flow(baseline):
        raise RuntimeError("IEEE-57 base case did not converge.")

    # A candidate must be removable without disconnecting the physical graph.
    import networkx as nx
    graph = nx.Graph()
    for idx, row in baseline.line[baseline.line.in_service].iterrows():
        graph.add_edge(int(row.from_bus), int(row.to_bus), line=int(idx))
    bridge_lines = {graph.edges[u, v]["line"] for u, v in nx.bridges(graph)}
    candidates = baseline.res_line.loc[baseline.line.in_service, "loading_percent"].dropna()
    ranked = [int(i) for i in candidates.sort_values(ascending=False).index if int(i) not in bridge_lines]
    selected = ranked[:count]
    if len(selected) != count:
        raise RuntimeError("Could not select enough non-bridge line contingencies.")
    return selected


def select_curtailed_loads(net: pp.pandapowerNet, target_served_fraction: float = 0.20) -> list[int]:
    """Select a reproducible demand-curtailment set for the severe stage.

    The 20% target is a scenario anchor motivated by the approximately 80%
    immediate post-Maria light reduction reported by Román et al. It is not a
    measurement of IEEE-57 load loss.
    """
    total = float(net.load.p_mw.sum())
    served = total
    curtailed: list[int] = []
    for idx, p_mw in net.load.p_mw.sort_values(ascending=False).items():
        if served - float(p_mw) >= total * target_served_fraction:
            curtailed.append(int(idx))
            served -= float(p_mw)
    return curtailed


def load_groups_for_recovery(net: pp.pandapowerNet, curtailed: list[int]) -> list[list[int]]:
    """Split curtailed demand into three near-equal pickup groups."""
    groups: list[list[int]] = []
    remaining = sorted(curtailed, key=lambda i: float(net.load.at[i, "p_mw"]))
    target_group_mw = sum(float(net.load.at[i, "p_mw"]) for i in curtailed) / 3
    for _ in range(2):
        group: list[int] = []
        group_mw = 0.0
        while remaining and group_mw < target_group_mw:
            idx = remaining.pop(0)
            group.append(idx)
            group_mw += float(net.load.at[idx, "p_mw"])
        groups.append(group)
    groups.append(remaining)
    return groups


def write_scenario(net: pp.pandapowerNet, outage_lines: list[int], path: Path) -> pd.DataFrame:
    """Create a transparent, editable scenario interface for later GIS input."""
    curtailed = select_curtailed_loads(net)
    load_groups = load_groups_for_recovery(net, curtailed)
    rows = [{"step": 0, "event": "baseline", "element_type": "", "element_id": "", "status": "", "notes": "Intact IEEE-57 network"}]
    rows += [{"step": 1, "event": "disaster", "element_type": "line", "element_id": i, "status": "out", "notes": "Representative outage selected by base-case loading"} for i in outage_lines]
    rows += [{"step": 1, "event": "disaster", "element_type": "load", "element_id": i, "status": "out", "notes": "Representative demand curtailment; 20% severe-stage availability target"} for i in curtailed]
    for step, (line, loads) in enumerate(zip(reversed(outage_lines), load_groups), start=2):
        rows.append({"step": step, "event": "restore", "element_type": "line", "element_id": line, "status": "in", "notes": f"Network restoration action {step - 1}"})
        rows += [{"step": step, "event": "restore", "element_type": "load", "element_id": i, "status": "in", "notes": f"Demand pickup action {step - 1}"} for i in loads]
    scenario = pd.DataFrame(rows)
    scenario.to_csv(path, index=False)
    return scenario


def execute_scenario(net: pp.pandapowerNet, scenario: pd.DataFrame) -> pd.DataFrame:
    records = []
    for step in sorted(scenario.step.unique()):
        actions = scenario[scenario.step == step]
        for action in actions.itertuples():
            if action.element_type in {"line", "load"}:
                getattr(net, action.element_type).loc[int(action.element_id), "in_service"] = action.status == "in"
        converged = run_power_flow(net)
        event = "; ".join(actions.event.unique())
        restored = ", ".join(f"{a.element_type} {a.element_id}" for a in actions.itertuples() if a.event == "restore") or "None"
        record = {"step": step, "event": event, "restored_asset": restored, "out_of_service_lines": int((~net.line.in_service).sum())}
        record.update(metrics(net, converged))
        records.append(record)
    return pd.DataFrame(records)


def make_plots(results: pd.DataFrame, output: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    axes[0].plot(results.step, results.load_served_pct, marker="o", color="#067bc2")
    axes[0].set(title="Modeled demand restored", xlabel="Restoration step", ylabel="Load served (%)", ylim=(0, 105))
    axes[1].plot(results.step, results.vmin_pu, marker="o", color="#d1495b")
    axes[1].axhline(0.95, color="gray", linestyle="--", linewidth=1, label="0.95 p.u. reference")
    axes[1].set(title="Minimum bus voltage", xlabel="Restoration step", ylabel="Vmin (p.u.)")
    axes[1].legend()
    for axis in axes:
        axis.grid(alpha=0.25)
        axis.set_xticks(results.step)
    fig.suptitle("IEEE-57 Representative Disaster / Restoration Scenario", fontweight="bold")
    fig.tight_layout()
    fig.savefig(output, dpi=180, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run IEEE-57 disaster/restoration demo.")
    parser.add_argument("--outdir", type=Path, default=ROOT / "outputs", help="Directory for CSV and PNG outputs")
    args = parser.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)

    net = pn.case57()
    outages = select_outages(net)
    scenario_path = ROOT / "scenario.csv"
    scenario = write_scenario(net, outages, scenario_path)
    results = execute_scenario(net, scenario)
    results.to_csv(args.outdir / "restoration_results.csv", index=False)
    make_plots(results, args.outdir / "restoration_summary.png")

    print("IEEE-57 disaster/restoration simulation complete")
    print(f"Selected representative outage lines: {outages}")
    print(results.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print(f"\nResults: {args.outdir / 'restoration_results.csv'}")
    print(f"Plot:    {args.outdir / 'restoration_summary.png'}")


if __name__ == "__main__":
    main()
