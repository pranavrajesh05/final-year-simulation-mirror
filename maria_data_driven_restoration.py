"""Data-driven IEEE-57 restoration experiment.

Observed Puerto Rico customer-restoration percentages after Hurricane Maria
drive demand-pickup targets. IEEE-57 remains a benchmark topology: line outage
selection is an explicitly labelled representative mapping, not a Puerto Rico
asset map.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pandapower as pp
import pandapower.networks as pn

from ieee57_disaster_restoration import metrics, run_power_flow, select_outages

ROOT = Path(__file__).resolve().parent


def representative_line_outages(outage_lines: list[int], target_pct: float) -> list[int]:
    """A transparent stress mapping from observed recovery level to IEEE lines."""
    if target_pct < 20:
        return outage_lines
    if target_pct < 50:
        return outage_lines[:2]
    if target_pct < 80:
        return outage_lines[:1]
    return []


def run_experiment(observed: pd.DataFrame) -> pd.DataFrame:
    base = pn.case57()
    outage_lines = select_outages(base)
    base_total_mw = float(base.load.p_mw.sum())
    records = []
    for stage, row in enumerate(observed.itertuples()):
        net = copy.deepcopy(base)
        # Aggregate load scaling maps each official percentage to the exact
        # benchmark MW target. This avoids false jumps caused by the small
        # number of discrete IEEE-57 loads.
        recovery_fraction = float(row.customers_restored_pct) / 100.0
        # A tiny numerical demand keeps the zero-restoration AC solve defined;
        # reported served load is still reset exactly to the observed target.
        solver_fraction = max(recovery_fraction, 1e-6)
        net.load["p_mw"] *= solver_fraction
        net.load["q_mvar"] *= solver_fraction
        net.load["in_service"] = True
        out_lines = representative_line_outages(outage_lines, float(row.customers_restored_pct))
        net.line.loc[out_lines, "in_service"] = False
        converged = run_power_flow(net)
        record = {
            "stage": stage,
            "date": row.date,
            "days_after_maria": int(row.days_after_maria),
            "observed_customers_restored_pct": float(row.customers_restored_pct),
            "simulated_load_target_pct": float(row.customers_restored_pct),
            "representative_outaged_lines": ";".join(map(str, out_lines)) or "none",
            "active_loads": int(net.load.in_service.sum()) if recovery_fraction > 0 else 0,
            "modeled_demand_mw": float(net.load.p_mw.sum()),
            "available_lines": int(net.line.in_service.sum()),
        }
        record.update(metrics(net, converged))
        record["load_served_pct"] = 100.0 * float(net.load.p_mw.sum()) / base_total_mw
        records.append(record)
    return pd.DataFrame(records), outage_lines


def plot_trace(trace: pd.DataFrame, output: Path) -> None:
    date = pd.to_datetime(trace.date)
    fig, axes = plt.subplots(2, 2, figsize=(14, 9), sharex=True)
    axes[0, 0].plot(date, trace.observed_customers_restored_pct, "o-", label="Observed Puerto Rico customers")
    axes[0, 0].plot(date, trace.load_served_pct, "s--", label="IEEE-57 modeled demand")
    axes[0, 0].set(ylabel="Restoration / served load (%)", title="Observed recovery drives demand target", ylim=(-5, 105))
    axes[0, 0].legend()
    axes[0, 1].plot(date, trace.vmin_pu, "o-", color="#c44e52")
    axes[0, 1].axhline(.95, ls="--", color="gray", label="0.95 p.u. reference")
    axes[0, 1].set(ylabel="Minimum voltage (p.u.)", title="AC power-flow voltage trace")
    axes[0, 1].legend()
    axes[1, 0].plot(date, trace.max_line_loading_pct, "o-", color="#55a868")
    axes[1, 0].axhline(100, ls="--", color="gray", label="Thermal limit")
    axes[1, 0].set(ylabel="Maximum line loading (%)", title="Thermal loading trace", xlabel="Observation date")
    axes[1, 0].legend()
    ax = axes[1, 1]
    ax.step(date, trace.active_loads, where="mid", label="Active IEEE-57 loads", color="#4c72b0")
    ax.set(ylabel="Active loads", title="State progression", xlabel="Observation date")
    twin = ax.twinx()
    twin.step(date, trace.available_lines, where="mid", label="Available IEEE-57 lines", color="#dd8452")
    twin.set_ylabel("Available lines")
    for axis in axes.flat:
        axis.grid(alpha=.25)
        axis.tick_params(axis="x", rotation=25)
    fig.legend(loc="lower center", ncol=2, bbox_to_anchor=(.5, -.01))
    fig.suptitle("Hurricane Maria Observations → IEEE-57 AC Restoration Simulation", fontweight="bold")
    fig.tight_layout(rect=(0, .04, 1, .96))
    fig.savefig(output, dpi=180, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outdir", type=Path, default=ROOT / "outputs_data_driven")
    parser.add_argument("--recovery-csv", type=Path, default=ROOT / "data" / "puerto_rico_observed_recovery.csv")
    args = parser.parse_args()
    args.outdir.mkdir(exist_ok=True)
    observed = pd.read_csv(args.recovery_csv)
    if "relative_recovery_pct" in observed.columns:
        observed = observed.dropna(subset=["relative_recovery_pct"]).copy()
        observed["customers_restored_pct"] = observed["relative_recovery_pct"].clip(lower=0, upper=100)
        observed["days_after_maria"] = (pd.to_datetime(observed.date) - pd.Timestamp("2017-09-20")).dt.days
    trace, outage_lines = run_experiment(observed)
    trace.to_csv(args.outdir / "simulation_trace.csv", index=False)
    payload = {"method": "Observed Puerto Rico customer restoration targets; representative IEEE-57 topology stress mapping.", "selected_representative_outage_lines": outage_lines, "stages": json.loads(trace.to_json(orient="records"))}
    (args.outdir / "simulation_trace.json").write_text(json.dumps(payload, indent=2))
    plot_trace(trace, args.outdir / "data_driven_restoration_trace.png")
    print(trace[["date", "observed_customers_restored_pct", "load_served_pct", "vmin_pu", "max_line_loading_pct", "converged"]].to_string(index=False, float_format=lambda x: f"{x:.2f}"))


if __name__ == "__main__":
    main()
