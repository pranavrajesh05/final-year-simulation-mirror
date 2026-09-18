"""Self-contained static HTML report (backup for the live dashboard)."""

from __future__ import annotations

import base64
import html
import json

from backend import config
from backend.reporting.charts import POLICY_STYLE
from backend.simulation.contingency import list_scenarios


def _img(path) -> str:
    try:
        data = base64.b64encode(path.read_bytes()).decode()
        return f'<img src="data:image/png;base64,{data}" alt="{html.escape(path.stem)}">'
    except OSError:
        return ""


def _esc(v) -> str:
    return html.escape("—" if v is None else str(v))


def _table(headers, rows) -> str:
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _validation_section() -> str:
    f = config.VALIDATION_DIR / "validation_report.json"
    if not f.exists():
        return "<p>Validation report not generated.</p>"
    v = json.loads(f.read_text())["checks"]
    rows = [
        ["V1", _esc(v["V1"]["name"]), f"max |ΔVm| = {v['V1']['max_abs_dvm_pu']:.2e} pu", _esc("PASS" if v["V1"]["passed"] else "FAIL")],
        ["V2", _esc(v["V2"]["name"]), f"{v['V2']['computed_usd_per_h']} vs {v['V2']['published_usd_per_h']} $/h", _esc("PASS" if v["V2"]["passed"] else "FAIL")],
        ["V3", _esc(v["V3"]["name"]), f"{v['V3']['both_converged']}/{v['V3']['cases']} both converged, max |ΔVm| = {v['V3']['max_abs_dvm_pu']:.2e} pu", _esc("PASS" if v["V3"]["passed"] else "FAIL")],
    ]
    if v["V4"].get("available"):
        detail = "; ".join(f"{t}: {r['samples']} samples, max |ΔVm| = {r['pandapower_max_abs_dvm_pu']:.2e} pu" for t, r in v["V4"]["by_type"].items())
        rows.append(["V4", _esc(v["V4"]["name"]), _esc(detail), _esc("PASS" if v["V4"]["passed"] else "FAIL")])
    return _table(["Check", "What", "Result", "Status"], rows)


def _ml_section() -> str:
    f = config.MODEL_DIR / "metrics.json"
    if not f.exists():
        return "<p>Surrogate not trained.</p>"
    m = json.loads(f.read_text())
    d = m["dataset"]
    reg = [[_esc(r["label"]), f"{r['xgboost']['R2']:.3f}", f"{r['xgboost']['MAE']:.4f}", f"{r['mlp']['R2']:.3f}", f"{r['mlp']['MAE']:.4f}"]
           for r in m["regression"].values()]
    c = m["classification"]["y_feasible"]
    k = f"best_in_top{config.TOP_K}"
    return (f"<p>{d['samples']} AC-labelled samples from {d['scenarios']} simulated scenarios; test on {d['test_scenarios']} unseen scenarios "
            f"({_esc(d['split'])}).</p>"
            + _table(["Target", "XGB R²", "XGB MAE", "MLP R²", "MLP MAE"], reg)
            + _table(["Feasibility", "accuracy", "ROC AUC", "unsafe rate (pred. feasible)"],
                     [[name, f"{c[name]['accuracy']:.3f}", f"{c[name]['roc_auc']:.3f}", f"{c[name]['unsafe_rate_of_predicted_feasible']:.3f}"] for name in ("xgboost", "mlp")])
            + _table(["Ranking", "decisions", "top-1 agreement", f"AC-best in top-{config.TOP_K}"],
                     [[name, r["decisions"], f"{r['top1_agreement']:.3f}", f"{r[k]:.3f}"] for name, r in m["ranking"].items()])
            + f"<p>Latency: XGBoost {m['latency']['xgboost']['ms_per_50_candidates']:.2f} ms per 50 candidates; "
              f"AC evaluation {m['latency']['reference_ac_power_flow_ms_per_candidate']:.1f} ms per candidate.</p>")


def _scenario_section(sid: str) -> str:
    f = config.OUTPUT_DIR / sid / "results.json"
    if not f.exists():
        return ""
    r = json.loads(f.read_text())
    sc, dmg, comp = r["scenario"], r["damage"], r["comparison"]
    ds = dmg["damaged_state"]
    d = config.OUTPUT_DIR / sid
    cons = [[_esc(c["component_type"]), _esc(c["id"]), _esc(c.get("status") + (f" {c.get('derate_pct')}%" if c.get("status") == "derated" else "")),
             _esc(c.get("risk")), _esc(c.get("flood_depth_m")), _esc(c.get("note"))] for c in sc["contingencies"]]
    comp_rows = [[_esc(POLICY_STYLE.get(x["policy"], ("", x["policy"]))[1]), f"{x['final_served_pct']:.1f}%",
                  f"{(x.get('critical_served_pct') or 0):.0f}%", f"{x.get('served_pct_at_6h', 0):.1f}%",
                  f"{x.get('served_pct_at_24h', 0):.1f}%", f"{x.get('served_pct_at_72h', 0):.1f}%",
                  x["restoration_steps"], f"{x['ens_mwh']:.0f}", x["ac_solves"], f"{x['wall_time_s']:.1f}",
                  _esc(x.get("ens_vs_ac_only_pct")), _esc(x.get("ac_solve_reduction_pct"))] for x in comp["rows"]]
    main = r["plans"].get("hybrid_ml") or r["plans"].get("ac_only")
    plan_rows = [[s["step"], f"{s['t_end_h']:.2f}", _esc(s["action"]["label"]), f"{s['score']['S']:.4f}",
                  f"{s['state']['load_served_pct']:.1f}%", _esc(s["state"]["vmin_pu"]), _esc(s["rationale"])] for s in main["steps"]]
    return f"""
<section id="{sid}">
  <h2>{_esc(sid)} · {_esc(sc.get('name'))}</h2>
  <p>{_esc(sc.get('description'))}</p>
  {_table(['Type', 'ID', 'Status', 'Risk', 'Depth (m)', 'Note'], cons)}
  <div class="kpis">
    <div><b>{ds['load_served_pct']:.1f}%</b><span>load served after damage</span></div>
    <div><b>{ds['energized_buses']}/{ds['total_buses']}</b><span>buses energized</span></div>
    <div><b>{ds['islands']}</b><span>energized islands</span></div>
    <div><b>{dmg['emergency']['shed_mw']:.0f} MW</b><span>shed: {_esc(dmg['emergency']['method'])}</span></div>
    <div><b>{ds.get('critical_served_pct', 100):.0f}%</b><span>critical load served after damage</span></div>
  </div>
  <h3>Policy comparison (common horizon {comp['horizon_h']:.1f} h)</h3>
  {_table(['Policy', 'Final served', 'Critical', '6 h', '24 h', '72 h', 'Steps', 'ENS MWh', 'AC solves', 'Wall s', 'ENS vs AC-only %', 'AC reduction %'], comp_rows)}
  {_img(d / 'recovery_curves.png')}
  {_img(d / 'policy_comparison.png')}
  <h3>Restoration plan: {_esc(POLICY_STYLE.get(main['policy'], ('', main['policy']))[1])} (every step AC-verified)</h3>
  {_table(['#', 't (h)', 'Action', 'S(a)', 'Served', 'Vmin', 'Rationale'], plan_rows)}
  <p class="files">Exports: <a href="{sid}/comparison.csv">comparison.csv</a> ·
  {' · '.join(f'<a href="{sid}/plan_{p}.csv">plan_{p}.csv</a>' for p in r['plans'])}</p>
</section>"""


def build_index():
    scenarios = [s["id"] for s in list_scenarios()]
    nav = " · ".join(f'<a href="#{s}">{s}</a>' for s in scenarios)
    body = "".join(_scenario_section(s) for s in scenarios)
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Restoration Planner Report</title>
<style>
:root{{--bg:#fff;--fg:#1d2330;--muted:#5d6678;--line:#dde2ea;--accent:#1f6fd1}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1015;--fg:#d7d9e4;--muted:#8b8fa3;--line:#2a2d3a;--accent:#4da3ff}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,Segoe UI,Roboto,sans-serif;margin:0}}
main{{max-width:1100px;margin:auto;padding:24px 16px 60px}} a{{color:var(--accent)}}
h1{{margin:0 0 4px}} h2{{margin-top:36px;border-top:1px solid var(--line);padding-top:20px}}
table{{width:100%;border-collapse:collapse;margin:8px 0 14px;font-size:12.5px;display:block;overflow-x:auto}}
th,td{{border-bottom:1px solid var(--line);padding:5px 7px;text-align:left;vertical-align:top}} th{{color:var(--muted);font-weight:600}}
img{{max-width:100%;background:#fff;border:1px solid var(--line);border-radius:6px;margin:8px 0}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin:10px 0}}
.kpis div{{border:1px solid var(--line);border-radius:8px;padding:8px 10px}} .kpis b{{font-size:18px;display:block}} .kpis span{{color:var(--muted);font-size:12px}}
.muted{{color:var(--muted)}}
</style></head><body><main>
<h1>Post-flood grid restoration: simulation and plan report</h1>
<p class="muted">IEEE 57-bus (PGLib-OPF v23.07) · Kerala 2018 flood use case mapped illustratively onto the benchmark (not the KSEB network) ·
ML proposes, AC power flow verifies · repair durations RTS-GMLC.</p>
<p>Scenarios: {nav}</p>
<h2>Model validation</h2>{_validation_section()}
<h2>ML surrogate</h2>{_ml_section()}
{body}
</main></body></html>"""
    path = config.OUTPUT_DIR / "index.html"
    path.write_text(doc)
    return path
