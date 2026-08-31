import { useEffect, useRef, useState } from 'react'
import traceData from './simulation_trace.json'
import './App.css'

const stages = traceData.stages
const width = 760
const height = 270
const x = (index) => 55 + index * ((width - 90) / (stages.length - 1))
const y = (value) => 225 - value * 1.7

export default function App() {
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const timer = useRef(null)
  const current = stages[step]

  useEffect(() => {
    if (!playing) return undefined
    timer.current = window.setInterval(() => setStep((n) => n === stages.length - 1 ? 0 : n + 1), 1200)
    return () => window.clearInterval(timer.current)
  }, [playing])

  const line = stages.map((row, i) => `${x(i)},${y(row.load_served_pct)}`).join(' ')
  return <main>
    <header><p className="eyebrow">DATA-DRIVEN ELECTRICAL RESTORATION</p><h1>Hurricane Maria → IEEE‑57</h1><p>Play through the official Puerto Rico recovery observations and see the corresponding AC power-flow state.</p></header>
    <section className="controls"><button onClick={() => setStep(Math.max(0, step - 1))}>← Previous</button><button className="play" onClick={() => setPlaying(!playing)}>{playing ? 'Pause' : 'Play trace'}</button><button onClick={() => setStep(Math.min(stages.length - 1, step + 1))}>Next →</button><input aria-label="Simulation stage" type="range" min="0" max={stages.length - 1} value={step} onChange={(e) => setStep(Number(e.target.value))}/></section>
    <section className="stage"><div><span>Historical observation</span><strong>{current.date}</strong><em>Day {current.days_after_maria} after Maria</em></div><div><span>Observed customers restored</span><strong>{current.observed_customers_restored_pct.toFixed(1)}%</strong><em>Official PREPA / DOE / USACE record</em></div><div><span>Modeled IEEE‑57 demand</span><strong>{current.load_served_pct.toFixed(1)}%</strong><em>{current.modeled_demand_mw.toFixed(1)} MW in AC power flow</em></div><div><span>Electrical health</span><strong>{current.vmin_pu.toFixed(3)} p.u.</strong><em>{current.converged ? 'AC power flow converged' : 'Not converged'}</em></div></section>
    <section className="chart"><h2>Restoration trace</h2><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Modeled demand restoration through historical stages"><line className="axis" x1="55" y1="225" x2="730" y2="225"/><line className="axis" x1="55" y1="25" x2="55" y2="225"/><text x="8" y="32">100%</text><text x="18" y="229">0%</text><polyline className="trace" points={line}/>{stages.map((row, i) => <g key={row.date}><circle className={i === step ? 'point active' : 'point'} cx={x(i)} cy={y(row.load_served_pct)} r={i === step ? 8 : 5}/><text className="date" x={x(i)} y="250">{row.date.slice(5)}</text></g>)}</svg></section>
    <section className="state"><div><h2>Current modeled state</h2><p><b>Representative outaged lines:</b> {current.representative_outaged_lines}</p><p><b>Available lines:</b> {current.available_lines} / 63</p><p><b>Maximum line loading:</b> {current.max_line_loading_pct.toFixed(2)}%</p></div><div className="note"><b>Important boundary</b><p>Puerto Rico’s observed recovery sets the aggregate demand target. The IEEE‑57 outage lines are representative benchmark assumptions, not real Puerto Rico asset failures.</p></div></section>
  </main>
}
