import { useEffect, useRef, useState } from 'react'
import { listNetworks, loadNetwork, applyContingency, generatePlan } from './api.js'
import NetworkGraph from './NetworkGraph.jsx'

const ELEMENT_GROUPS = [
  { type: 'line', catalog: 'lines', label: 'Line' },
  { type: 'trafo', catalog: 'trafos', label: 'Transformer' },
  { type: 'gen', catalog: 'gens', label: 'Generator' },
  { type: 'load', catalog: 'loads', label: 'Load' },
  { type: 'ext_grid', catalog: 'ext_grids', label: 'External grid' },
]

function Metric({ label, value, fmt }) {
  return (
    <div className="metric">
      <div className="label">{label}</div>
      <div className="value">{fmt ? fmt(value) : value ?? '—'}</div>
    </div>
  )
}

function StateBadge({ state }) {
  if (!state) return null
  return <span className={`badge ${state}`}>{state}</span>
}

const fmtPct = (v) => (v == null ? '—' : `${v.toFixed(1)}%`)
const fmtPu = (v) => (v == null || Number.isNaN(v) ? '—' : `${v.toFixed(3)} pu`)
const fmtMw = (v) => (v == null ? '—' : `${v.toFixed(1)} MW`)

function Metrics({ state }) {
  if (!state) return null
  return (
    <>
      <div className="metric-grid">
        <Metric label="Load served" value={state.load_served_pct} fmt={fmtPct} />
        <Metric label="Unsupplied" value={state.unsupplied_load_mw} fmt={fmtMw} />
        <Metric label="Min voltage" value={state.vmin_pu} fmt={fmtPu} />
        <Metric label="Max line loading" value={state.max_line_loading_pct} fmt={fmtPct} />
        <Metric label="Energized buses" value={state.energized_buses} />
        <Metric label="Thermal violations" value={state.thermal_violations} />
        <Metric label="Voltage violations" value={state.voltage_violations} />
        <Metric label="Converged" value={state.converged ? 'yes' : 'no'} />
      </div>
      <div style={{ marginTop: 10 }}>
        <StateBadge state={state.state_class} />
        {state.shed_load_mw > 0 && (
          <span className="note"> · load shed: {state.shed_load_mw.toFixed(1)} MW</span>
        )}
        {state.diagnosis && <span className="note"> · {state.diagnosis}</span>}
      </div>
    </>
  )
}

export default function App() {
  const [networks, setNetworks] = useState([])
  const [networkId, setNetworkId] = useState('ieee57')
  const [elements, setElements] = useState(null)
  const [healthy, setHealthy] = useState(null)
  const [healthyLayout, setHealthyLayout] = useState(null)
  const [selected, setSelected] = useState({})
  const [post, setPost] = useState(null)
  const [postLayout, setPostLayout] = useState(null)
  const [planData, setPlanData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const plan = planData?.plan
  const comparison = planData?.comparison
  const reportPath = planData?.report?.report_path

  const positions = planData?.positions ?? healthyLayout?.positions

  async function init() {
    setBusy(true)
    setError(null)
    try {
      setNetworks(await listNetworks())
      await doLoad(networkId)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    init()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function doLoad(id) {
    setBusy(true)
    setError(null)
    try {
      const res = await loadNetwork(id)
      setElements(res.elements)
      setHealthy(res.healthy_state)
      setHealthyLayout(res.layout)
      setPost(null)
      setPostLayout(null)
      setPlanData(null)
      setSelected({})
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  function toggleSelection(type, id) {
    const key = `${type}-${id}`
    setSelected((s) => ({ ...s, [key]: !s[key] }))
  }

  function selectedOutages() {
    return Object.entries(selected)
      .filter(([, on]) => on)
      .map(([key]) => {
        const [type, id] = key.split('-')
        return { element_type: type, element_id: Number(id) }
      })
  }

  async function onApplyContingency() {
    setBusy(true)
    setError(null)
    try {
      const res = await applyContingency(networkId, selectedOutages(), 'scenario')
      setPost(res.post_contingency_state)
      setPostLayout(res.layout)
      setPlanData(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  async function onGeneratePlan() {
    setBusy(true)
    setError(null)
    try {
      const res = await generatePlan(networkId, selectedOutages(), 'scenario')
      setPlanData(res)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const withPositions = (layout) => (layout ? { ...layout, positions } : null)

  return (
    <main>
      <h1>Power-System Simulation &amp; Restoration</h1>
      <p className="subtitle">
        Select a network, inject contingencies, watch the degradation, and replay the
        data-driven restoration.
      </p>
      {error && <div className="error">{error}</div>}

      <section className="section">
        <h2>1 · Network selection</h2>
        <div className="row">
          <select value={networkId} onChange={(e) => setNetworkId(e.target.value)}>
            {networks.length === 0 && (
              <option value="ieee57" disabled>{busy ? 'Loading…' : 'No networks'}</option>
            )}
            {networks.map((n) => (
              <option key={n.id} value={n.id}>{n.name}</option>
            ))}
          </select>
          <button onClick={() => doLoad(networkId)} disabled={busy}>Load network</button>
          <button onClick={init} disabled={busy}>Refresh</button>
        </div>
      </section>

      <section className="section">
        <h2>2 · Healthy state</h2>
        <Metrics state={healthy} />
        <NetworkGraph layout={healthyLayout} />
      </section>

      {elements && (
        <section className="section">
          <h2>3 · Contingency configuration</h2>
          <p className="subtitle">Select components to take out of service (multi-select).</p>
          {ELEMENT_GROUPS.map(({ type, catalog, label }) => {
            const list = elements[catalog] || []
            if (list.length === 0) return null
            return (
              <div key={type} style={{ marginBottom: 10 }}>
                <div className="label" style={{ color: 'var(--muted)', fontSize: 12, marginBottom: 6 }}>{label}s</div>
                <div className="chips">
                  {list.map((el) => {
                    const key = `${type}-${el.index}`
                    return (
                      <span
                        key={key}
                        className={`chip ${selected[key] ? 'active' : ''}`}
                        onClick={() => toggleSelection(type, el.index)}
                      >
                        {label} {el.index}
                      </span>
                    )
                  })}
                </div>
              </div>
            )
          })}
          <div className="controls">
            <button className="primary" onClick={onApplyContingency} disabled={busy}>
              Apply contingency
            </button>
            <span className="note">{Object.values(selected).filter(Boolean).length} selected</span>
          </div>
        </section>
      )}

      {post && (
        <section className="section">
          <h2>4 · Post-contingency impact — the degraded system</h2>
          <Metrics state={post} />
          <NetworkGraph layout={withPositions(postLayout)} />
        </section>
      )}

      {elements && (
        <section className="section">
          <h2>5 · Restoration</h2>
          <div className="controls">
            <button className="primary" onClick={onGeneratePlan} disabled={busy}>Generate restoration plan</button>
          </div>
          {plan && <PlanView plan={plan} comparison={comparison} reportPath={reportPath} />}
        </section>
      )}

      {plan && (
        <section className="section">
          <h2>6 · Degradation &amp; recovery playback</h2>
          <p className="subtitle">
            Healthy → after contingency → each restoration step. Every frame is a real
            power-flow solve from the backend.
          </p>
          <Playback
            key={planData?.report?.report_path ?? 'empty'}
            frames={buildFrames(healthy, healthyLayout, post, postLayout, plan, positions)}
            baselineLayout={postLayout}
          />
        </section>
      )}
    </main>
  )
}

function buildFrames(healthy, healthyLayout, post, postLayout, plan, positions) {
  const frames = []
  if (healthyLayout) frames.push({ label: 'Healthy', layout: withPos(healthyLayout, positions), state: healthy })
  if (postLayout) frames.push({ label: 'After contingency', layout: withPos(postLayout, positions), state: post })
  if (plan) {
    for (const s of plan.steps) {
      frames.push({
        label: `Step ${s.step} · restore ${s.action.element_type} ${s.action.element_id}`,
        layout: withPos(s.layout, positions),
        state: s.state,
      })
    }
  }
  return frames
}

function withPos(layout, positions) {
  if (!layout) return null
  return { ...layout, positions: layout.positions ?? positions }
}

function Playback({ frames, baselineLayout }) {
  const [frame, setFrame] = useState(0)
  const [playing, setPlaying] = useState(false)
  const timer = useRef(null)

  useEffect(() => {
    if (!playing) return undefined
    timer.current = window.setInterval(
      () => setFrame((f) => (f >= frames.length - 1 ? 0 : f + 1)),
      1100,
    )
    return () => window.clearInterval(timer.current)
  }, [playing, frames.length])

  const current = frames[frame]
  if (!current) return null

  return (
    <div>
      <div className="controls">
        <button onClick={() => setFrame((f) => Math.max(0, f - 1))}>← Prev</button>
        <button className="primary" onClick={() => setPlaying(!playing)}>
          {playing ? '⏸ Pause' : '▶ Play'}
        </button>
        <button onClick={() => setFrame((f) => Math.min(frames.length - 1, f + 1))}>Next →</button>
        <input
          aria-label="Frame" type="range" min="0" max={frames.length - 1}
          value={frame} onChange={(e) => setFrame(Number(e.target.value))}
          style={{ flex: 1, minWidth: 160 }}
        />
        <span className="note">{frame + 1} / {frames.length}</span>
      </div>

      <div className="row" style={{ marginBottom: 10 }}>
        {frames.map((f, i) => (
          <button key={i} className={`step-btn ${i === frame ? 'current' : ''}`} onClick={() => setFrame(i)}>
            {i === 0 ? 'Healthy' : i === 1 ? 'Damaged' : `S${i - 1}`}
          </button>
        ))}
      </div>

      <p className="note" style={{ margin: '2px 0 8px' }}>
        <strong>{current.label}</strong> — served {fmtPct(current.state?.load_served_pct)} ·
        Vmin {fmtPu(current.state?.vmin_pu)} · max loading {fmtPct(current.state?.max_line_loading_pct)} ·
        thermal violations {current.state?.thermal_violations}
      </p>

      <NetworkGraph layout={current.layout} baseline={frame >= 2 ? baselineLayout : null} />
    </div>
  )
}

function PlanView({ plan, comparison, reportPath }) {
  const steps = plan.steps || []
  const [current, setCurrent] = useState(0)
  const step = steps[current]

  const title = plan.stopped_because === 'target_recovery_achieved'
    ? 'Target recovery achieved'
    : `Stopped: ${plan.stopped_because?.replace(/_/g, ' ')}`

  return (
    <div>
      <p className="note" style={{ margin: '8px 0' }}>
        {steps.length} restoration step{steps.length === 1 ? '' : 's'} · {title} ·
        final load served {fmtPct(plan.final_state?.load_served_pct)}
        {reportPath && (
          <> · report: <code>{reportPath.split('/').slice(-1)[0]}</code></>
        )}
      </p>

      <div className="controls">
        {steps.map((s, i) => (
          <button key={i} className={`step-btn ${i === current ? 'current' : ''}`} onClick={() => setCurrent(i)}>
            {s.step}
          </button>
        ))}
      </div>

      {step && (
        <div>
          <div style={{ margin: '10px 0' }}>
            <strong>Step {step.step}:</strong> restore {step.action.element_type} {step.action.element_id}
            <span className="note"> · score {step.score.toFixed(3)} · OPF {(step.opf?.verified ? step.opf.method : 'unverified')}</span>
          </div>
          <Metrics state={step.state} />
        </div>
      )}

      {comparison && (
        <div style={{ marginTop: 18 }}>
          <h2>Strategy comparison</h2>
          <table>
            <thead>
              <tr><th>Strategy</th><th>Steps</th><th>Final load served</th></tr>
            </thead>
            <tbody>
              {Object.entries(comparison).map(([name, r]) => (
                <tr key={name}>
                  <td>{name}</td>
                  <td>{r.n_steps}</td>
                  <td>{fmtPct(r.final_state?.load_served_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
