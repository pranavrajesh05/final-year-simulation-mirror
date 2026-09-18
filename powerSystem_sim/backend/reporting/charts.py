"""Static charts for reports (PNG)."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

POLICY_STYLE = {
    "hybrid_ml": ("#2a78d6", "Hybrid ML + AC verify"),
    "ac_only": ("#1b9e77", "AC-only greedy"),
    "priority_pjm": ("#d95f02", "Priority rule (PJM-style)"),
}


def _step_xy(curve, horizon, total):
    xs, ys = [], []
    for i, p in enumerate(curve):
        if i:
            xs.append(p["t_h"])
            ys.append(ys[-1])
        xs.append(p["t_h"])
        ys.append(100 * p["served_mw"] / total)
    xs.append(max(horizon, curve[-1]["t_h"]))
    ys.append(ys[-1])
    return xs, ys


def scenario_charts(result: dict, out_dir) -> dict:
    plans = result["plans"]
    comp = result["comparison"]
    horizon = comp["horizon_h"]
    total = result["damage"]["damaged_state"]["total_load_mw"]
    paths = {}

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    for pol, plan in plans.items():
        color, label = POLICY_STYLE.get(pol, ("#333", pol))
        xs, ys = _step_xy(plan["curve"], horizon, total)
        axes[0].plot(xs, ys, color=color, label=label, linewidth=2 if pol in ("hybrid_ml", "ac_only") else 1.3)
        crit_total = plan["final_state"].get("critical_total_mw") or 0
        if pol == "hybrid_ml" and crit_total:
            cx, cy = [], []
            for i, pt in enumerate(plan["curve"]):
                if i:
                    cx.append(pt["t_h"]); cy.append(cy[-1])
                cx.append(pt["t_h"]); cy.append(100 * pt["critical_served_mw"] / crit_total)
            cx.append(max(horizon, plan["curve"][-1]["t_h"])); cy.append(cy[-1])
            axes[0].plot(cx, cy, color=color, linestyle="--", linewidth=1.4, label="critical load (hybrid ML)")
        steps = [0] + [s["step"] for s in plan["steps"]]
        served = [100 * plan["initial_state"]["served_mw"] / total] + [s["state"]["load_served_pct"] for s in plan["steps"]]
        axes[1].plot(steps, served, color=color, label=label, marker="o", markersize=2.5,
                     linewidth=2 if pol in ("hybrid_ml", "ac_only") else 1.3)
    axes[0].set(title="Served load vs time", xlabel="Hours after damage", ylabel="Load served (%)", ylim=(0, 102))
    if horizon > 72:
        axes[0].set_xscale("symlog", linthresh=10)
    axes[1].set(title="Served load vs restoration step", xlabel="Restoration step", ylabel="Load served (%)", ylim=(0, 102))
    for ax in axes:
        ax.grid(alpha=0.25)
        ax.spines[["top", "right"]].set_visible(False)
    axes[1].legend(frameon=False, fontsize=8, loc="lower right")
    fig.suptitle(f"{result['scenario']['id']} - {result['scenario'].get('name', '')}", fontweight="bold")
    fig.tight_layout()
    p = out_dir / "recovery_curves.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    paths["recovery_png"] = str(p)

    rows = comp["rows"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.6))
    names = [POLICY_STYLE.get(r["policy"], ("#333", r["policy"]))[1] for r in rows]
    colors = [POLICY_STYLE.get(r["policy"], ("#333", ""))[0] for r in rows]
    axes[0].barh(names, [r["ens_mwh"] for r in rows], color=colors)
    axes[0].set(title=f"Energy not served (MWh, horizon {horizon:.1f} h)")
    axes[1].barh(names, [r["ac_solves"] for r in rows], color=colors)
    axes[1].set(title="AC power-flow solves (computational cost)")
    for ax in axes:
        ax.invert_yaxis()
        ax.grid(axis="x", alpha=0.25)
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    p = out_dir / "policy_comparison.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    paths["comparison_png"] = str(p)
    return paths
