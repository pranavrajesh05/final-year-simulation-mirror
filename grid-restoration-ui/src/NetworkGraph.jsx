const W = 1000
const H = 620

const C = {
  edge: '#4a5164',
  damaged: '#e05561',
  tripped: '#e6a23c',
  overloaded: '#ff7a45',
  restored: '#37c48c',
  busOk: '#4da3ff',
  busBand: '#e6a23c',
  busDead: '#262a36',
  busDeadStroke: '#4a5164',
  gen: '#37c48c',
  load: '#8b8fa3',
}

const pos = (positions, id) => positions?.[id] ?? positions?.[String(id)]
const highlighted = (highlight, key) => Array.isArray(highlight) ? highlight.includes(key) : highlight === key

function edgeStyle(el, kind, statusByKey) {
  const key = `${kind}:${el.id}`
  const initial = statusByKey?.[key]
  if (!el.in_service) {
    return initial === 'tripped'
      ? { stroke: C.tripped, width: 2.2, dash: '4 4', label: 'tripped (undamaged)' }
      : { stroke: C.damaged, width: 2.4, dash: '7 5', label: initial === 'derated' ? 'derated' : 'damaged / out' }
  }
  if (el.loading_pct != null && el.loading_pct > 100) return { stroke: C.overloaded, width: 3.5, label: 'overloaded' }
  if (initial && initial !== 'derated') return { stroke: C.restored, width: 3, label: 'restored' }
  return { stroke: C.edge, width: 1.8, label: 'in service' }
}

function Edge({ el, kind, statusByKey, positions, highlight }) {
  const a = pos(positions, el.from_bus)
  const b = pos(positions, el.to_bus)
  if (!a || !b) return null
  const s = edgeStyle(el, kind, statusByKey)
  const hl = highlighted(highlight, `${kind}:${el.id}`)
  return (
    <g>
      {hl && <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke="#fff" strokeOpacity={0.35} strokeWidth={10} />}
      <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={s.stroke} strokeWidth={s.width} strokeDasharray={s.dash}>
        <title>{`${kind === 'line' ? 'Line' : 'Transformer'} ${kind === 'line' ? 'L' : 'T'}${el.id} · B${el.from_bus}–B${el.to_bus} · ${s.label}${el.loading_pct != null ? ` · loading ${el.loading_pct}%` : ''}`}</title>
      </line>
    </g>
  )
}

function Bus({ bus, positions, highlight }) {
  const p = pos(positions, bus.id)
  if (!p) return null
  let fill = C.busDead
  let stroke = C.busDeadStroke
  if (bus.vm_pu != null) {
    fill = bus.vm_pu < 0.95 || bus.vm_pu > 1.05 ? C.busBand : C.busOk
    stroke = 'transparent'
  }
  const hl = highlighted(highlight, `bus:${bus.id}`)
  return (
    <g>
      <circle cx={p[0]} cy={p[1]} r={hl ? 12 : 8} fill={fill} stroke={hl ? '#fff' : stroke} strokeWidth={hl ? 2.5 : 1}>
        <title>{`Bus B${bus.id}${bus.vm_pu != null ? ` · ${bus.vm_pu.toFixed(3)} pu` : ' · de-energized'}${bus.in_service ? '' : ' · substation out'}`}</title>
      </circle>
      <text x={p[0] + 9} y={p[1] - 8} className="bus-label">{bus.id}</text>
    </g>
  )
}

function Gen({ el, positions, highlight }) {
  const p = pos(positions, el.bus)
  if (!p) return null
  const [x, y] = p
  const hl = highlighted(highlight, `gen:${el.id}`)
  const on = el.in_service
  const points = `${x},${y - 22} ${x - 9},${y - 9} ${x + 9},${y - 9}`
  return (
    <polygon points={points} fill={on ? C.gen : 'transparent'} stroke={hl ? '#fff' : on ? C.gen : C.damaged} strokeWidth={hl ? 2.5 : 1.5}>
      <title>{`Generator ${el.name} (${el.fuel}${el.black_start ? ', black-start' : ''}) @ B${el.bus} · ${el.p_mw ?? 0} / ${el.max_p_mw} MW${on ? '' : ' · OFF'}`}</title>
    </polygon>
  )
}

function Load({ el, positions, highlight }) {
  const p = pos(positions, el.bus)
  if (!p) return null
  const [x, y] = p
  const frac = el.in_service ? el.served_frac ?? 1 : 0
  const hl = highlighted(highlight, `load:${el.id}`)
  return (
    <g>
      <rect x={x - 5} y={y + 10} width={10} height={10} rx={1.5} fill="transparent" stroke={frac < 1 ? C.damaged : C.load}
        strokeWidth={hl ? 2.5 : 1.2} />
      <rect x={x - 5} y={y + 10 + 10 * (1 - frac)} width={10} height={10 * frac} fill={C.load} />
      <title>{`Load ${el.name} @ B${el.bus} · ${(frac * el.p_nominal).toFixed(1)} / ${el.p_nominal} MW served`}</title>
    </g>
  )
}

export default function NetworkGraph({ positions, snapshot, statusByKey, highlight, caption }) {
  if (!positions || !snapshot) return null
  return (
    <div>
      {caption && <p className="note" style={{ margin: '0 0 6px' }}>{caption}</p>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="IEEE 57-bus network" className="network">
        {(snapshot.lines || []).map((el) => <Edge key={`l-${el.id}`} el={el} kind="line" statusByKey={statusByKey} positions={positions} highlight={highlight} />)}
        {(snapshot.trafos || []).map((el) => <Edge key={`t-${el.id}`} el={el} kind="trafo" statusByKey={statusByKey} positions={positions} highlight={highlight} />)}
        {(snapshot.loads || []).map((el) => <Load key={`ld-${el.id}`} el={el} positions={positions} highlight={highlight} />)}
        {(snapshot.gens || []).map((el) => <Gen key={`g-${el.id}`} el={el} positions={positions} highlight={highlight} />)}
        {(snapshot.buses || []).map((bus) => <Bus key={`b-${bus.id}`} bus={bus} positions={positions} highlight={highlight} />)}
      </svg>
      <Legend />
    </div>
  )
}

function Legend() {
  const line = (color, text, dash) => (
    <span key={text} className="legend-item">
      <svg width="22" height="10"><line x1="0" y1="5" x2="22" y2="5" stroke={color} strokeWidth="3" strokeDasharray={dash} /></svg>
      {text}
    </span>
  )
  const shape = (render, text) => (
    <span key={text} className="legend-item"><svg width="14" height="14">{render}</svg>{text}</span>
  )
  return (
    <div className="legend">
      {line(C.edge, 'in service')}
      {line(C.damaged, 'damaged / out', '5 4')}
      {line(C.tripped, 'tripped (switchable)', '3 3')}
      {line(C.overloaded, 'overloaded >100%')}
      {line(C.restored, 'restored')}
      {shape(<circle cx="7" cy="7" r="6" fill={C.busOk} />, 'bus 0.95–1.05 pu')}
      {shape(<circle cx="7" cy="7" r="6" fill={C.busBand} />, 'bus outside band')}
      {shape(<circle cx="7" cy="7" r="6" fill={C.busDead} stroke={C.busDeadStroke} />, 'de-energized')}
      {shape(<polygon points="7,1 13,13 1,13" fill={C.gen} />, 'generator')}
      {shape(<rect x="2" y="2" width="10" height="10" fill={C.load} />, 'load (fill = served share)')}
    </div>
  )
}
