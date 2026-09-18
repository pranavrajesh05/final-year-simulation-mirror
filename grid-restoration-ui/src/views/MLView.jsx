import { useEffect, useState } from 'react'
import { getMlMetrics } from '../api.js'
import { Bars } from '../charts.jsx'
import { ErrorBox, fmt, Loading, Metric, Section } from '../components.jsx'

export default function MLView() {
  const [m, setM] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => { getMlMetrics().then(setM).catch(setError) }, [])
  if (error) return <ErrorBox error={error} />
  if (!m) return <Loading text="Loading surrogate metrics…" />

  const d = m.dataset
  const c = m.classification.y_feasible
  const lat = m.latency
  const acPerCand = lat.reference_ac_power_flow_ms_per_candidate
  const mlPerCand = lat.xgboost.ms_per_50_candidates / 50
  const k = Object.keys(m.ranking.xgboost).find((x) => x.startsWith('best_in_top'))

  return (
    <>
      <Section title="ML surrogate (architecture block 7)"
        note="Training data is simulation-generated: a seeded ensemble of random flood-like N-k contingencies, where every candidate at every decision was labelled with a full AC power flow. The train/test split is by scenario, so test scenarios are unseen damage patterns; demo scenarios S1–S6 were never used for training.">
        <div className="metric-grid">
          <Metric label="Samples" value={d.samples.toLocaleString()} sub={`${d.scenarios} scenarios`} />
          <Metric label="Train / test" value={`${d.train_samples.toLocaleString()} / ${d.test_samples.toLocaleString()}`}
            sub={`${d.train_scenarios} / ${d.test_scenarios} scenarios`} />
          <Metric label="Features" value={d.features} sub={d.split} />
          <Metric label="AC-feasible share" value={fmt.pct(100 * d.feasible_rate)} />
          <Metric label="ML inference / candidate" value={`${mlPerCand.toFixed(3)} ms`} sub="XGBoost, 5 models" tone="good" />
          <Metric label="AC evaluation / candidate" value={`${acPerCand.toFixed(1)} ms`} sub="network copy + Newton-Raphson" />
        </div>
      </Section>

      <div className="two-col">
        <Section title="Ranking quality on unseen scenarios">
          <table className="compact">
            <thead><tr><th>Model</th><th>Decisions</th><th>AC-best = ML top-1</th><th>AC-best in ML {k?.replace('best_in_', '')}</th></tr></thead>
            <tbody>{Object.entries(m.ranking).map(([name, r]) => (
              <tr key={name}><td>{name}</td><td>{r.decisions}</td><td>{fmt.pct(100 * r.top1_agreement)}</td><td>{fmt.pct(100 * r[k])}</td></tr>
            ))}</tbody>
          </table>
          <p className="note">Top-K candidates are always re-verified with AC power flow, so a ranking miss costs extra AC solves, never an unsafe action.</p>
        </Section>
        <Section title="Feasibility classifier (physics gate outcome)">
          <table className="compact">
            <thead><tr><th>Metric</th><th>XGBoost</th><th>MLP</th></tr></thead>
            <tbody>
              {['accuracy', 'precision', 'recall', 'f1', 'roc_auc', 'unsafe_rate_of_predicted_feasible'].map((key) => (
                <tr key={key}><td>{key.replaceAll('_', ' ')}</td><td>{fmt.num(c.xgboost[key], 3)}</td><td>{fmt.num(c.mlp[key], 3)}</td></tr>
              ))}
            </tbody>
          </table>
        </Section>
      </div>

      <Section title="Outcome regression on unseen scenarios">
        <table className="compact">
          <thead><tr><th>Target</th><th>XGB MAE</th><th>XGB RMSE</th><th>XGB R²</th><th>MLP MAE</th><th>MLP RMSE</th><th>MLP R²</th></tr></thead>
          <tbody>{Object.entries(m.regression).map(([t, r]) => (
            <tr key={t}>
              <td>{r.label}</td>
              <td>{fmt.num(r.xgboost.MAE, 4)}</td><td>{fmt.num(r.xgboost.RMSE, 4)}</td><td><strong>{fmt.num(r.xgboost.R2, 3)}</strong></td>
              <td>{fmt.num(r.mlp.MAE, 4)}</td><td>{fmt.num(r.mlp.RMSE, 4)}</td><td>{fmt.num(r.mlp.R2, 3)}</td>
            </tr>
          ))}</tbody>
        </table>
      </Section>

      <Section title="What drives the predicted score (XGBoost feature importance)">
        <Bars rows={m.feature_importance_S} value={(r) => r.importance} label={(r) => r.feature} format={(v) => v.toFixed(3)} />
      </Section>
    </>
  )
}
