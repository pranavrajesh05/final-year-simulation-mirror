import { useState } from 'react'
import { runCustom } from '../api.js'
import NetworkGraph from '../NetworkGraph.jsx'
import { Badge, ErrorBox, fmt, KpiRow, Loading, Section, StateBadge } from '../components.jsx'

export function statusMap(components) {
  const m = {}
  for (const c of components || []) m[c.key] = c.initial_state || c.state
  return m
}

const EXAMPLE = {
  id: 'FLOOD_PIPELINE_DEMO',
  name: 'Flood pipeline hand-off example',
  description: 'Contingency list as produced by the asset impact assessment (block 4).',
  source: 'flood_pipeline',
  contingencies: [
    { component_type: 'line', id: 7, status: 'out', risk: 'high', flood_depth_m: 1.8, note: 'tower in flood zone' },
    { component_type: 'trafo', id: 10, status: 'out', repairable: false, risk: 'high', flood_depth_m: 2.2,
      note: 'transformer destroyed, replacement beyond the horizon' },
    { component_type: 'gen', id: 6, status: 'derated', derate_pct: 30, risk: 'medium', flood_depth_m: 0.6 },
  ],
  load_priority: { 9: 3, 31: 3, 25: 3, 8: 2 },
}

function PipelineStep({ title, state, detail, last }) {
  return (
    <div className={`pipe-step ${last ? 'last' : ''}`}>
      <div className="pipe-title">{title}</div>
      {state && <div className="pipe-value">{fmt.pct(state.load_served_pct)}</div>}
      {state && <div className="pipe-sub">{state.converged ? `${state.energized_buses}/57 buses` : 'did not converge'}</div>}
      {detail && <div className="pipe-sub">{detail}</div>}
    </div>
  )
}

export default function ScenarioView({ overview, network, scenarioId, setScenarioId, result, loading, onCustom }) {
  const [custom, setCustom] = useState(JSON.stringify(EXAMPLE, null, 2))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const scenario = overview.scenarios.find((s) => s.id === scenarioId)
  const dmg = result?.damage

  async function submit() {
    setErr(null)
    setBusy(true)
    try {
      onCustom(await runCustom(JSON.parse(custom)))
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Section title="Flood scenario (architecture block 4 → 5 hand-off)"
        note="Each scenario is a contingency list in the same JSON contract the flood pipeline produces, including load priority classes and equipment that cannot be repaired within the horizon. IEEE-57 components are a benchmark abstraction of the affected assets.">
        <div className="scenario-grid">
          {overview.scenarios.map((s) => (
            <button key={s.id} className={`scenario-card ${s.id === scenarioId ? 'active' : ''}`} onClick={() => setScenarioId(s.id)}>
              <div className="row between"><strong>{s.id}</strong><small>{s.n_contingencies} contingenc{s.n_contingencies === 1 ? 'y' : 'ies'}</small></div>
              <div className="scenario-name">{s.name}</div>
              <div className="note small">{s.description}</div>
            </button>
          ))}
        </div>
      </Section>

      {loading && <Loading text={`Simulating ${scenarioId}: damage, emergency control and all restoration policies…`} />}

      {dmg && (
        <>
          <Section title={`${scenario?.name || scenarioId}: contingency list`}>
            <table>
              <thead><tr><th>Component</th><th>Status</th><th>Flood risk</th><th>Depth</th><th>Repair (h)</th><th>Note</th></tr></thead>
              <tbody>
                {result.scenario.contingencies.map((c, i) => {
                  const comp = dmg.components.find((x) => x.key === `${c.component_type}:${c.id}`)
                  return (
                    <tr key={i}>
                      <td><strong>{comp?.name || `${c.component_type} ${c.id}`}</strong> <span className="note">({c.component_type})</span></td>
                      <td>{c.status === 'derated' ? <Badge tone="warn">derated {c.derate_pct}%</Badge> : <Badge tone="bad">out</Badge>}</td>
                      <td>{c.risk ? <Badge tone={{ high: 'bad', medium: 'warn', low: 'good' }[c.risk]}>{c.risk}</Badge> : '—'}</td>
                      <td>{c.flood_depth_m != null ? `${c.flood_depth_m} m` : '—'}</td>
                      <td>{comp?.repairable === false ? <Badge tone="bad">not repairable</Badge>
                        : comp?.repair_h ? comp.repair_h.toFixed(0) : '—'}</td>
                      <td className="note">{c.note}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </Section>

          <Section title="Electrical simulation (block 5): from damage to an operable damaged state">
            <div className="pipeline">
              <PipelineStep title="Healthy (OPF dispatch)" state={dmg.healthy_state} />
              <PipelineStep title="Damage injected" state={dmg.immediate_state} />
              <PipelineStep title="Protection cascade" state={dmg.post_cascade_state} detail={`${dmg.cascade_events.length} overload trip(s)`} />
              <PipelineStep title="Emergency control" state={dmg.damaged_state}
                detail={`${dmg.emergency.method} · shed ${fmt.mw(dmg.emergency.shed_mw)}`} last />
            </div>
            <div style={{ marginTop: 14 }}><KpiRow state={dmg.damaged_state} extra={[
              { label: 'Grid state', value: <StateBadge state={dmg.damaged_state.state_class} /> },
            ]} /></div>
            <p className="note">
              Critical feeders (priority 3): {fmt.mw(dmg.damaged_state.critical_total_mw, 0)} total,
              {' '}{fmt.pct(dmg.damaged_state.critical_served_pct)} served after the damage — the restoration plan picks these up first.
            </p>
            <p className="note">
              Emergency control {dmg.emergency.verified ? 'verified by AC power flow' : 'could not remove all violations (reported)'}.
              Shed loads: {dmg.emergency.shed_loads.slice(0, 10).map((l) => `${l.name} −${l.shed_mw} MW`).join(', ') || 'none'}
              {dmg.emergency.shed_loads.length > 10 ? ` (+${dmg.emergency.shed_loads.length - 10} more)` : ''}.
            </p>
          </Section>

          <div className="two-col">
            <Section title="Damaged network">
              <NetworkGraph positions={network.positions} snapshot={dmg.snapshot} statusByKey={statusMap(dmg.components)} />
            </Section>
            <Section title="Affected components">
              <table className="compact">
                <thead><tr><th>Element</th><th>State</th><th>Cause</th></tr></thead>
                <tbody>
                  {dmg.components.map((c) => (
                    <tr key={c.key}>
                      <td><strong>{c.name}</strong></td>
                      <td><Badge tone={{ damaged: 'bad', tripped: 'warn', derated: 'warn' }[c.state]}>{c.state}</Badge></td>
                      <td className="note">{c.cause}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="note">damaged = needs a crew for its repair time · tripped = undamaged, switchable · derated = reduced capability</p>
            </Section>
          </div>
        </>
      )}

      <Section title="Run a contingency list from the flood pipeline"
        note="Paste the block-4 output (component type, id, status, derating, flood risk/depth). The same simulation, planning and verification run on it.">
        <textarea className="json-input" rows={12} value={custom} onChange={(e) => setCustom(e.target.value)} spellCheck={false} />
        <div className="controls">
          <button className="primary" onClick={submit} disabled={busy}>{busy ? 'Simulating…' : 'Simulate & plan'}</button>
        </div>
        <ErrorBox error={err} />
      </Section>
    </>
  )
}
