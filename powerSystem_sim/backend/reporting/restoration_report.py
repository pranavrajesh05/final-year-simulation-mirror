"""Markdown restoration report generation."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from backend import config


def write_report(
    network_id: str,
    scenario_id: str,
    contingency: list[dict],
    healthy: dict,
    post_contingency: dict,
    plan: dict,
    comparison: dict | None = None,
    report_dir: Path | None = None,
) -> dict:
    report_dir = report_dir or config.REPORTS_DIR
    report_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = f"{network_id}_{scenario_id}_{timestamp}"
    md_path = report_dir / f"{slug}.md"
    png_path = report_dir / f"{slug}_recovery.png"

    _recovery_plot(plan, png_path)
    _write_markdown(md_path, network_id, scenario_id, contingency, healthy,
                    post_contingency, plan, comparison, png_path.name)

    return {"report_path": str(md_path), "report_markdown": md_path.read_text()}


def _recovery_plot(plan: dict, path: Path) -> None:
    steps = plan["steps"]
    if not steps:
        fig, ax = plt.subplots()
        ax.text(0.5, 0.5, "No restoration steps", ha="center")
        fig.savefig(path, dpi=120)
        plt.close(fig)
        return

    x = [0] + [s["step"] for s in steps]
    served = [plan["baseline_state"]["load_served_pct"]] + [
        s["state"]["load_served_pct"] for s in steps
    ]
    vmin = [plan["baseline_state"]["vmin_pu"]] + [
        s["state"]["vmin_pu"] for s in steps
    ]

    fig, ax1 = plt.subplots(figsize=(8, 4))
    ax1.plot(x, served, "o-", color="#067bc2", label="Load served (%)")
    ax1.set_ylabel("Load served (%)", color="#067bc2")
    ax1.set_ylim(0, 105)
    ax1.set_xlabel("Restoration step")
    ax1.grid(alpha=0.25)

    ax2 = ax1.twinx()
    ax2.plot(x, vmin, "s--", color="#d1495b", label="Vmin (p.u.)")
    ax2.set_ylabel("Vmin (p.u.)", color="#d1495b")
    ax2.axhline(0.95, color="gray", linestyle=":", linewidth=1)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _write_markdown(path, network_id, scenario_id, contingency, healthy,
                    post_contingency, plan, comparison, png_name) -> None:
    lines = []
    lines.append(f"# Restoration Report — {network_id.upper()}")
    lines.append("")
    lines.append(f"- **Scenario**: {scenario_id}")
    lines.append(f"- **Generated**: {datetime.now().isoformat(timespec='seconds')}")
    lines.append(f"- **Method**: sequential AC power-flow restoration (quasi-static)")
    lines.append("")
    lines.append("## 1. Healthy state")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    for k, v in healthy.items():
        if not _scalar(v):
            continue
        lines.append(f"| {k} | {_fmt(v)} |")
    lines.append("")
    lines.append("## 2. Contingency definition")
    lines.append("")
    if contingency:
        for c in contingency:
            lines.append(f"- {c['element_type']} {c['element_id']} → out")
    else:
        lines.append("- (none)")
    lines.append("")
    lines.append("## 3. Post-contingency impact")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    for k, v in post_contingency.items():
        if not _scalar(v):
            continue
        lines.append(f"| {k} | {_fmt(v)} |")
    lines.append("")
    lines.append(f"**Classification**: `{post_contingency.get('state_class')}`")
    if post_contingency.get("diagnosis"):
        lines.append(f"  \n**Diagnosis**: {post_contingency['diagnosis']}")
    lines.append("")
    lines.append("## 4. Restoration plan")
    lines.append("")
    lines.append("| Step | Action | Score | Load served (%) | Vmin (p.u.) | Max loading (%) | OPF |")
    lines.append("|---|---|---|---|---|---|---|")
    for s in plan["steps"]:
        st = s["state"]
        opf = s.get("opf") or {}
        opf_str = (f"{opf.get('method')}: ver" if opf.get("verified") else "unverified")
        lines.append(
            f"| {s['step']} | {s['action']['element_type']} {s['action']['element_id']} "
            f"| {s['score']:.3f} | {st['load_served_pct']:.1f} | {st['vmin_pu']:.3f} "
            f"| {_max_loading(st):.1f} | {opf_str} |"
        )
    lines.append("")
    lines.append(f"![Recovery trace]({png_name})")
    lines.append("")
    lines.append(f"**Stopped because**: {plan['stopped_because']}")
    lines.append("")
    lines.append("## 5. Final recovered state")
    lines.append("")
    final = plan["final_state"]
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    for k, v in final.items():
        if not _scalar(v):
            continue
        lines.append(f"| {k} | {_fmt(v)} |")
    lines.append("")
    if comparison:
        lines.append("## 6. Strategy comparison")
        lines.append("")
        lines.append("| Strategy | Restoration steps | Final load served (%) |")
        lines.append("|---|---|---|")
        for name, result in comparison.items():
            served = result["final_state"]["load_served_pct"]
            n_steps = len(result["steps"])
            lines.append(f"| {name} | {n_steps} | {served:.1f} |")
        lines.append("")
    lines.append("## 7. Assumptions & limitations")
    lines.append("")
    lines.append("- Restoration uses sequential AC power flow (quasi-static), not "
                "electromagnetic transient simulation.")
    lines.append("- Black-start assumption: any in-service generator bus serves as a "
                "restoration source.")
    lines.append("- Scoring weights and thresholds are documented in `backend/config.py`.")
    lines.append("")
    lines.append("---")
    lines.append("*Generated by the power-system simulation & restoration platform.*")
    lines.append("")
    path.write_text("\n".join(lines))


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)


def _scalar(v) -> bool:
    return v is None or isinstance(v, (bool, int, float, str))


def _max_loading(state: dict) -> float:
    line = state.get("max_line_loading_pct")
    trafo = state.get("max_trafo_loading_pct")
    vals = [x for x in (line, trafo) if x is not None and x == x]
    return max(vals) if vals else 0.0
