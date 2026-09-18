import { POLICY_COLOR, POLICY_LABEL } from './components.jsx'

function ticks(min, max, n = 5) {
  if (max <= min) return [min]
  const step = (max - min) / (n - 1)
  return Array.from({ length: n }, (_, i) => min + i * step)
}

/**
 * Step-line chart of served load (%) vs x. series: [{id, points:[{x,y}], color, label, width}]
 */
export function StepChart({ series, xLabel, yLabel = 'Load served (%)', height = 260, marker, logX = false, yMin = 0, yMax = 100 }) {
  const W = 760
  const H = height
  const m = { l: 48, r: 16, t: 12, b: 36 }
  const xs = series.flatMap((s) => s.points.map((p) => p.x))
  const xMax = Math.max(1e-6, ...xs)
  const tx = (x) => {
    if (logX) return m.l + (Math.log10(1 + x) / Math.log10(1 + xMax)) * (W - m.l - m.r)
    return m.l + (x / xMax) * (W - m.l - m.r)
  }
  const ty = (y) => H - m.b - ((y - yMin) / (yMax - yMin)) * (H - m.t - m.b)
  const path = (pts) => {
    let d = ''
    pts.forEach((p, i) => {
      if (i === 0) d += `M${tx(p.x)},${ty(p.y)}`
      else d += `H${tx(p.x)}V${ty(p.y)}`
    })
    return d
  }
  const xt = logX ? [0, 1, 10, 100, 1000].filter((v) => v <= xMax * 1.01) : ticks(0, xMax)
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart">
        {ticks(yMin, yMax).map((v) => (
          <g key={`y${v}`}>
            <line x1={m.l} x2={W - m.r} y1={ty(v)} y2={ty(v)} className="grid" />
            <text x={m.l - 6} y={ty(v) + 3} textAnchor="end">{Math.round(v)}</text>
          </g>
        ))}
        {xt.map((v) => (
          <text key={`x${v}`} x={tx(v)} y={H - m.b + 14} textAnchor="middle">{v >= 10 ? Math.round(v) : Number(v).toFixed(1)}</text>
        ))}
        <text x={(W + m.l) / 2} y={H - 4} textAnchor="middle">{xLabel}</text>
        <text x={12} y={H / 2} textAnchor="middle" transform={`rotate(-90 12 ${H / 2})`}>{yLabel}</text>
        {series.map((s) => (
          <path key={s.id} d={path(s.points)} fill="none" stroke={s.color} strokeWidth={s.width || 2} />
        ))}
        {marker != null && (
          <line x1={tx(marker)} x2={tx(marker)} y1={m.t} y2={H - m.b} stroke="#e05561" strokeDasharray="4 3" />
        )}
      </svg>
      {series.length > 1 && (
        <div className="legend">
          {series.map((s) => (
            <span key={s.id} className="legend-item"><i style={{ background: s.color }} />{s.label}</span>
          ))}
        </div>
      )}
    </div>
  )
}

export function policyCurveSeries(plans, horizon, total, useSteps = false) {
  return Object.entries(plans).map(([pol, plan]) => {
    const pts = useSteps
      ? [{ x: 0, y: plan.initial_state.load_served_pct }, ...plan.steps.map((s) => ({ x: s.step, y: s.state.load_served_pct }))]
      : plan.curve.map((p) => ({ x: p.t_h, y: (100 * p.served_mw) / total }))
    const last = pts[pts.length - 1]
    if (!useSteps && horizon > last.x) pts.push({ x: horizon, y: last.y })
    return {
      id: pol, points: pts, color: POLICY_COLOR[pol] || '#ccc', label: POLICY_LABEL[pol] || pol,
      width: pol === 'hybrid_ml' || pol === 'ac_only' ? 2.6 : 1.6,
    }
  })
}

export function Bars({ rows, value, label, format = (v) => v, color = () => '#4da3ff' }) {
  const max = Math.max(1e-9, ...rows.map(value))
  return (
    <div className="bars">
      {rows.map((r, i) => (
        <div className="bar-row" key={i}>
          <div className="bar-label">{label(r)}</div>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${(100 * value(r)) / max}%`, background: color(r) }} />
          </div>
          <div className="bar-value">{format(value(r))}</div>
        </div>
      ))}
    </div>
  )
}
