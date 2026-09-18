export const POLICY_LABEL = {
  hybrid_ml: 'Hybrid ML + AC verify',
  ac_only: 'AC-only greedy',
  priority_pjm: 'Priority rule (PJM-style)',
  fixed: 'Fixed order',
  random: 'Random order',
}

export const POLICY_COLOR = {
  hybrid_ml: '#4da3ff',
  ac_only: '#37c48c',
  priority_pjm: '#e6a23c',
  fixed: '#a78bfa',
  random: '#8b8fa3',
}

export const fmt = {
  pct: (v, d = 1) => (v == null ? '—' : `${Number(v).toFixed(d)}%`),
  mw: (v, d = 1) => (v == null ? '—' : `${Number(v).toFixed(d)} MW`),
  pu: (v) => (v == null ? '—' : `${Number(v).toFixed(3)} pu`),
  h: (v) => (v == null ? '—' : `${Number(v).toFixed(2)} h`),
  num: (v, d = 2) => (v == null ? '—' : Number(v).toFixed(d)),
  sci: (v) => (v == null ? '—' : Number(v).toExponential(1)),
}

export function Metric({ label, value, sub, tone }) {
  return (
    <div className={`metric ${tone || ''}`}>
      <div className="label">{label}</div>
      <div className="value">{value ?? '—'}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

export function Badge({ children, tone }) {
  return <span className={`badge ${tone || ''}`}>{children}</span>
}

export function StateBadge({ state }) {
  if (!state) return null
  const tone = { NORMAL: 'good', DEGRADED: 'warn', 'PARTIAL BLACKOUT': 'bad', 'SEVERE BLACKOUT': 'bad' }[state]
  return <Badge tone={tone}>{state}</Badge>
}

export function Pass({ ok }) {
  if (ok == null) return <Badge>n/a</Badge>
  return ok ? <Badge tone="good">PASS</Badge> : <Badge tone="bad">FAIL</Badge>
}

export function Section({ title, right, children, note }) {
  return (
    <section className="section">
      {(title || right) && (
        <div className="section-head">
          {title && <h2>{title}</h2>}
          {right}
        </div>
      )}
      {note && <p className="note" style={{ marginTop: -6 }}>{note}</p>}
      {children}
    </section>
  )
}

export function KpiRow({ state, extra = [] }) {
  if (!state) return null
  return (
    <div className="metric-grid">
      <Metric label="Load served" value={fmt.pct(state.load_served_pct)}
        sub={`${fmt.mw(state.served_mw)} of ${fmt.mw(state.total_load_mw, 0)}`} />
      <Metric label="Buses energized" value={`${state.energized_buses} / ${state.total_buses}`}
        sub={`${state.islands} energized island${state.islands === 1 ? '' : 's'}`} />
      <Metric label="Power losses" value={fmt.mw(state.losses_mw)} />
      <Metric label="Voltage violations" value={state.voltage_violations}
        sub={`0.95–1.05 pu band · Vmin ${fmt.pu(state.vmin_pu)}`}
        tone={state.voltage_violations ? 'warn' : ''} />
      <Metric label="Critical load served" value={fmt.pct(state.critical_served_pct)}
        sub={`${fmt.mw(state.critical_served_mw)} of ${fmt.mw(state.critical_total_mw, 0)}`}
        tone={state.critical_served_pct >= 99.9 ? 'good' : 'warn'} />
      <Metric label="Max line loading" value={fmt.pct(state.max_line_loading_pct)}
        sub={`${state.overloaded_branches} overloaded`} tone={state.overloaded_branches ? 'bad' : ''} />
      {extra.map((m) => <Metric key={m.label} {...m} />)}
    </div>
  )
}

export function Loading({ text = 'Loading…' }) {
  return <div className="loading"><span className="spinner" />{text}</div>
}

export function ErrorBox({ error }) {
  if (!error) return null
  return <div className="error">{String(error.message || error)}</div>
}
