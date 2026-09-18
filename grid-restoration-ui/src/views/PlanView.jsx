import { useEffect, useState } from 'react'
import CandidatesView from './CandidatesView.jsx'
import { exportUrl } from '../api.js'
import { StepChart } from '../charts.jsx'
import NetworkGraph from '../NetworkGraph.jsx'
import { Badge, fmt, KpiRow, Metric, POLICY_COLOR, POLICY_LABEL, Section } from '../components.jsx'
import { statusMap } from './ScenarioView.jsx'

function ScoreBars({ score }) {
  const items = [['L', 'load recovery'], ['B', 'buses energized'], ['T', 'thermal relief'], ['V', 'voltage improvement'], ['O', 'overload worsening']]
  const max = Math.max(1e-6, ...items.map(([k]) => Math.abs(score[k])))
  return (
    <div className="score-bars">
      {items.map(([k, label]) => (
        <div key={k} className="bar-row">
          <div className="bar-label">{k} · {label}</div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${(100 * Math.abs(score[k])) / max}%`, background: k === 'O' ? '#e05561' : '#4da3ff' }} /></div>
          <div className="bar-value">{fmt.num(score[k], 4)}</div>
        </div>
      ))}
      <div className="bar-row total"><div className="bar-label">S(a) = w1L + w2B + w3T + w4V − w5O</div><div /><div className="bar-value">{fmt.num(score.S, 4)}</div></div>
    </div>
  )
}

export default function PlanView({ result, network, scenarioId }) {
  const policies = Object.keys(result.plans)
  const [policy, setPolicy] = useState(policies.includes('hybrid_ml') ? 'hybrid_ml' : 'ac_only')
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [showCandidates, setShowCandidates] = useState(false)
  const plan = result.plans[policy]
  const n = plan.steps.length
  const current = step > 0 ? plan.steps[step - 1] : null
  const total = result.damage.damaged_state.total_load_mw
  const status = statusMap(result.damage.components)

  useEffect(() => { setStep(0); setPlaying(false) }, [policy, result.scenario.id])
  useEffect(() => {
    if (!playing) return
    if (step >= n) { setPlaying(false); return }
    const t = setTimeout(() => setStep((s) => s + 1), 900)
    return () => clearTimeout(t)
  }, [playing, step, n])

  const snapshot = current ? current.snapshot : result.damage.snapshot
  const state = current ? current.state : plan.initial_state
  const k = plan.kpis
  const horizon = plan.curve[plan.curve.length - 1].t_h
  const series = [{
    id: policy, color: POLICY_COLOR[policy], label: POLICY_LABEL[policy],
    points: [...plan.curve.map((p) => ({ x: p.t_h, y: (100 * p.served_mw) / total })), { x: horizon, y: (100 * plan.final_state.served_mw) / total }],
  }]
  const sid = result.scenario.id

  return (
    <>
      <Section title={`Restoration plan · ${sid}`}
        right={(
          <div className="row">
            <select value={policy} onChange={(e) => setPolicy(e.target.value)}>
              {policies.map((p) => <option key={p} value={p}>{POLICY_LABEL[p] || p}</option>)}
            </select>
            <a className="button-link" href={exportUrl(sid, `plan_${policy}.csv`)}>CSV</a>
          </div>
        )}>
        <div className="metric-grid">
          <Metric label="Load restored" value={`${fmt.mw(plan.final_state.served_mw, 0)} / ${fmt.mw(total, 0)}`}
            sub={`${fmt.pct(k.initial_served_pct)} → ${fmt.pct(k.final_served_pct)}`} tone="good" />
          <Metric label="Critical load" value={fmt.pct(k.critical_served_pct)}
            sub={`${fmt.mw(k.critical_total_mw, 0)} on priority feeders`} tone={k.critical_served_pct >= 99.9 ? 'good' : 'warn'} />
          <Metric label="Served at 6 / 24 / 72 h" value={`${fmt.pct(k.served_pct_at_6h, 0)} · ${fmt.pct(k.served_pct_at_24h, 0)} · ${fmt.pct(k.served_pct_at_72h, 0)}`} />
          <Metric label="Still unserved" value={fmt.mw(k.unserved_at_end_mw)}
            tone={k.unserved_at_end_mw > 0.5 ? 'bad' : ''} />
          <Metric label="Buses energized" value={`${k.final_energized_buses} / ${k.total_buses}`} />
          <Metric label="Power loss" value={fmt.mw(k.final_losses_mw)} />
          <Metric label="Voltage violations" value={k.final_voltage_violations} sub="0.95–1.05 pu band (gate: 0.94–1.06)" />
          <Metric label="Restoration steps" value={k.restoration_steps} sub={`${plan.dispatches.length} crew dispatches`} />
          <Metric label="Energy not served" value={`${fmt.num(k.ens_mwh, 0)} MWh`} sub={`over ${fmt.h(k.ens_horizon_h)}`} />
          <Metric label="Time to 95% load" value={fmt.h(k.time_to_95pct_h)} />
          <Metric label="AC solves" value={plan.compute.ac_solves} sub={`${plan.compute.wall_time_s}s wall · ${plan.compute.opf_solves} OPF`} />
        </div>
        <p className="note">Stop reason: <strong>{plan.stop_reason}</strong>. Every committed step passed the AC power-flow gate
          {k.redispatch_steps ? `; ${k.redispatch_steps} step(s) needed corrective generator redispatch` : ''}.
          Load pickups are sized for cold-load inrush and verified at that level.</p>
        {plan.outstanding?.unrepairable?.length > 0 && (
          <p className="note">Not repairable within the horizon: {plan.outstanding.unrepairable.map((u) => `${u.name} (${u.note || 'destroyed'})`).join('; ')}.</p>
        )}
      </Section>

      <div className="two-col wide-left">
        <Section title="Network playback">
          <div className="controls">
            <button onClick={() => setStep(0)} disabled={step === 0}>⏮</button>
            <button onClick={() => setStep((s) => Math.max(0, s - 1))} disabled={step === 0}>◀</button>
            <button className="primary" onClick={() => { if (step >= n) setStep(0); setPlaying((p) => !p) }}>{playing ? 'Pause' : 'Play'}</button>
            <button onClick={() => setStep((s) => Math.min(n, s + 1))} disabled={step >= n}>▶</button>
            <input type="range" min={0} max={n} value={step} onChange={(e) => setStep(Number(e.target.value))} />
            <span className="note">step {step} / {n}</span>
          </div>
          <NetworkGraph positions={network.positions} snapshot={snapshot} statusByKey={status}
            highlight={current?.action.element_type === 'bus' ? `bus:${current.action.element_id}` : current?.action.key} />
          <div style={{ marginTop: 10 }}><KpiRow state={state} /></div>
        </Section>

        <Section title={current ? `Step ${current.step} · t = ${fmt.h(current.t_end_h)}` : 'Damaged state (t = 0)'}>
          {!current && <p className="note">Press Play or step through the plan. Crews are dispatched to damaged components at t = 0 while operators switch undamaged equipment and pick up load.</p>}
          {current && (
            <>
              <h3 className="action-title">{current.action.label}</h3>
              <div className="row" style={{ gap: 6, marginBottom: 8 }}>
                <Badge tone="good">AC verified</Badge>
                {current.redispatched && <Badge tone="warn">with OPF redispatch</Badge>}
                <Badge>rank {current.rank} of {current.n_candidates}</Badge>
                {current.n_rejected > 0 && <Badge tone="bad">{current.n_rejected} rejected</Badge>}
                <Badge>{current.action.kind}</Badge>
              </div>
              <p className="rationale">{current.rationale}</p>
              <div className="metric-grid tight">
                <Metric label="Δ served" value={fmt.mw(current.delta.served_mw)} />
                <Metric label="Δ buses" value={current.delta.energized_buses} />
                <Metric label="Vmin" value={fmt.pu(current.state.vmin_pu)} />
                <Metric label="Max loading" value={fmt.pct(current.state.max_line_loading_pct)} />
              </div>
              <h4>Score breakdown (block 8)</h4>
              <ScoreBars score={current.score} />
              {current.predicted && (
                <p className="note">ML predicted S = {fmt.num(current.predicted.S, 4)}, ΔMW = {fmt.num(current.predicted.dL_mw, 1)},
                  P(feasible) = {fmt.num(current.predicted.p_feasible, 2)}; AC actual S = {fmt.num(current.score.S, 4)}.</p>
              )}
              {current.rejected.length > 0 && (
                <>
                  <h4>Rejected by the physics gate before this action</h4>
                  <table className="compact">
                    <tbody>{current.rejected.map((r) => (
                      <tr key={r.id}><td>#{r.rank} {r.label}</td><td className="note">{r.reasons.join('; ')}</td></tr>
                    ))}</tbody>
                  </table>
                </>
              )}
              {current.filtered.length > 0 && (
                <p className="note small">{current.n_filtered} action(s) filtered, e.g. {current.filtered.slice(0, 3).map((f) => `${f.label}: ${f.reason}`).join(' · ')}</p>
              )}
            </>
          )}
        </Section>
      </div>

      <Section title="Candidate ranking (blocks 6–9)"
        right={<button onClick={() => setShowCandidates((v) => !v)}>{showCandidates ? 'Hide' : 'Show'} first-decision candidates</button>}
        note="Every action above was chosen from a generated candidate list, ranked, and verified with AC power flow. This shows that list at the damaged state.">
        {showCandidates && <CandidatesView scenarioId={scenarioId || result.scenario.id} />}
      </Section>

      <Section title="Served load over time">
        <StepChart series={series} xLabel="hours after damage" logX={horizon > 72} marker={current?.t_end_h} />
      </Section>

      <div className="two-col">
        <Section title="Crew dispatch (repairs run in parallel)">
          <table className="compact">
            <thead><tr><th>Crew</th><th>Job</th><th>Start</th><th>Finish</th></tr></thead>
            <tbody>{plan.dispatches.map((d, i) => (
              <tr key={i}><td>{d.crew}</td><td>{d.label}</td><td>{fmt.h(d.start_h)}</td><td>{fmt.h(d.finish_h)}</td></tr>
            ))}</tbody>
          </table>
          {plan.dispatches.length === 0 && <p className="note">No crew repairs needed.</p>}
        </Section>
        <Section title="Full sequence">
          <div className="table-wrap short">
            <table className="compact">
              <thead><tr><th>#</th><th>t (h)</th><th>Action</th><th>Served</th></tr></thead>
              <tbody>{plan.steps.map((s) => (
                <tr key={s.step} className={s.step === step ? 'topk' : ''} onClick={() => setStep(s.step)} style={{ cursor: 'pointer' }}>
                  <td>{s.step}</td><td>{fmt.num(s.t_end_h, 2)}</td><td>{s.action.label}</td><td>{fmt.pct(s.state.load_served_pct)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </Section>
      </div>
    </>
  )
}
