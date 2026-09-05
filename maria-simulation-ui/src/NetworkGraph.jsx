const W = 1000
const H = 620

const C = {
  edge: '#4a5164',
  failed: '#e05561',
  overloaded: '#e6a23c',
  restored: '#37c48c',
  busOk: '#4da3ff',
  busLow: '#e6a23c',
  busDead: '#262a36',
  busDeadStroke: '#4a5164',
  gen: '#37c48c',
  load: '#8b8fa3',
  slack: '#c084fc',
}

const pos = (positions, id) => positions?.[id] ?? positions?.[String(id)]

function edgeStatus(el, baseline, kind) {
  if (!el.in_service) return 'failed'
  const wasOut = baseline?.[kind]?.find((b) => b.id === el.id && !b.in_service)
  if (wasOut) return 'restored'
  if (el.loading_pct != null && el.loading_pct >= 100) return 'overloaded'
  return 'ok'
}

function Edge({ el, kind, baseline, positions }) {
  const a = pos(positions, el.from_bus)
  const b = pos(positions, el.to_bus)
  if (!a || !b) return null
  const status = edgeStatus(el, baseline, kind)
  const stroke = { ok: C.edge, failed: C.failed, overloaded: C.overloaded, restored: C.restored }[status]
  const width = status === 'overloaded' ? 3.5 : status === 'restored' ? 3 : 2
  const dash = status === 'failed' ? '7 5' : undefined
  return (
    <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={stroke} strokeWidth={width} strokeDasharray={dash}>
      <title>{`${kind} ${el.id} · bus ${el.from_bus}→${el.to_bus}${el.loading_pct != null ? ` · loading ${el.loading_pct}%` : ''}${el.in_service ? '' : ' · OUT'}`}</title>
    </line>
  )
}

function Bus({ bus, positions }) {
  const p = pos(positions, bus.id)
  if (!p) return null
  let fill = C.busDead
  let stroke = C.busDeadStroke
  if (bus.vm_pu != null) {
    fill = bus.vm_pu < 0.95 ? C.busLow : C.busOk
    stroke = 'transparent'
  }
  return (
    <circle cx={p[0]} cy={p[1]} r={8} fill={fill} stroke={stroke} strokeWidth={1}>
      <title>{`Bus ${bus.id}${bus.vm_pu != null ? ` · ${bus.vm_pu.toFixed(3)} pu` : ' · de-energized'}`}</title>
    </circle>
  )
}

function Device({ kind, el, positions }) {
  const p = pos(positions, el.bus)
  if (!p) return null
  const [x, y] = p
  if (kind === 'gen') {
    const points = `${x},${y - 20} ${x - 8},${y - 8} ${x + 8},${y - 8}`
    return (
      <polygon points={points} fill={el.in_service ? C.gen : 'transparent'} stroke={el.in_service ? C.gen : C.failed} strokeWidth={1.5}>
        <title>{`Generator ${el.id} @ bus ${el.bus}${el.in_service ? '' : ' · OUT'}`}</title>
      </polygon>
    )
  }
  if (kind === 'ext_grid') {
    const points = `${x},${y - 24} ${x + 7},${y - 16} ${x},${y - 8} ${x - 7},${y - 16}`
    return (
      <polygon points={points} fill={el.in_service ? C.slack : 'transparent'} stroke={el.in_service ? C.slack : C.failed} strokeWidth={1.5}>
        <title>{`External grid (slack) @ bus ${el.bus}${el.in_service ? '' : ' · OUT'}`}</title>
      </polygon>
    )
  }
  const out = !el.in_service || el.p_mw === 0
  return (
    <rect x={x - 5} y={y + 10} width={10} height={10} rx={1.5}
      fill={out ? 'transparent' : C.load} stroke={out ? C.failed : C.load} strokeWidth={1.2}>
      <title>{`Load ${el.id} @ bus ${el.bus} · ${el.p_mw} MW${out ? ' · disconnected/shed' : ''}`}</title>
    </rect>
  )
}

export default function NetworkGraph({ layout, baseline, label }) {
  if (!layout?.positions) return null
  const positions = layout.positions
  return (
    <div>
      {label && <p className="note" style={{ margin: '4px 0 6px' }}>{label}</p>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Network topology"
        style={{ width: '100%', background: '#12141b', border: '1px solid var(--border)', borderRadius: 8 }}>
        {(layout.lines || []).map((el) => <Edge key={`l-${el.id}`} el={el} kind="lines" baseline={baseline} positions={positions} />)}
        {(layout.trafos || []).map((el) => <Edge key={`t-${el.id}`} el={el} kind="trafos" baseline={baseline} positions={positions} />)}
        {(layout.loads || []).map((el) => <Device key={`ld-${el.id}`} el={el} kind="load" positions={positions} />)}
        {(layout.gens || []).map((el) => <Device key={`g-${el.id}`} el={el} kind="gen" positions={positions} />)}
        {(layout.ext_grids || []).map((el) => <Device key={`e-${el.id}`} el={el} kind="ext_grid" positions={positions} />)}
        {(layout.buses || []).map((bus) => <Bus key={`b-${bus.id}`} bus={bus} positions={positions} />)}
      </svg>
      <Legend />
    </div>
  )
}

function Legend() {
  const item = (color, text, dash) => (
    <span key={text} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <svg width="22" height="10">
        <line x1="0" y1="5" x2="22" y2="5" stroke={color} strokeWidth="3" strokeDasharray={dash} />
      </svg>
      {text}
    </span>
  )
  const shape = (render, text) => (
    <span key={text} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <svg width="14" height="14">{render}</svg>
      {text}
    </span>
  )
  return (
    <div className="legend">
      {item(C.edge, 'in service')}
      {item(C.failed, 'failed / out', '5 4')}
      {item(C.overloaded, 'overloaded ≥100%')}
      {item(C.restored, 'restored')}
      {shape(<circle cx="7" cy="7" r="6" fill={C.busOk} />, 'bus ≥0.95 pu')}
      {shape(<circle cx="7" cy="7" r="6" fill={C.busLow} />, 'bus <0.95 pu')}
      {shape(<circle cx="7" cy="7" r="6" fill={C.busDead} stroke={C.busDeadStroke} />, 'de-energized')}
      {shape(<polygon points="7,1 13,13 1,13" fill={C.gen} />, 'generator')}
      {shape(<rect x="2" y="2" width="10" height="10" fill={C.load} />, 'load')}
      {shape(<polygon points="7,0 14,7 7,14 0,7" fill={C.slack} />, 'slack')}
    </div>
  )
}
