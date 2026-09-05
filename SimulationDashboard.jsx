import { useEffect, useRef, useState } from "react";

// Pass the generated simulation_trace.json `stages` array as the `trace` prop.
export default function SimulationDashboard({ trace }) {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const tickRef = useRef(null);
  const current = trace[step];

  useEffect(() => {
    if (!playing) return;
    tickRef.current = window.setInterval(() => {
      setStep((value) => (value >= trace.length - 1 ? 0 : value + 1));
    }, 1200);
    return () => window.clearInterval(tickRef.current);
  }, [playing, trace.length]);

  const points = trace.map((d, index) => `${20 + index * 90},${180 - d.load_served_pct * 1.4}`).join(" ");
  return (
    <section className="simulation-dashboard">
      <header><h2>Maria → IEEE-57 restoration playback</h2><p>{current.date} · day {current.days_after_maria}</p></header>
      <div className="controls"><button onClick={() => setStep(Math.max(0, step - 1))}>Previous</button><button onClick={() => setPlaying(!playing)}>{playing ? "Pause" : "Play"}</button><button onClick={() => setStep(Math.min(trace.length - 1, step + 1))}>Next</button></div>
      <div className="metrics"><span>Observed recovery <b>{current.observed_customers_restored_pct.toFixed(1)}%</b></span><span>Modeled load <b>{current.load_served_pct.toFixed(1)}%</b></span><span>Vmin <b>{current.vmin_pu.toFixed(3)} p.u.</b></span><span>Lines available <b>{current.available_lines}</b></span></div>
      <svg viewBox="0 0 500 220" role="img" aria-label="Modeled load served through restoration stages"><line x1="20" y1="180" x2="470" y2="180" stroke="currentColor"/><line x1="20" y1="20" x2="20" y2="180" stroke="currentColor"/><polyline fill="none" stroke="#1677ff" strokeWidth="4" points={points}/>{trace.map((d, i) => <circle key={d.date} cx={20 + i * 90} cy={180 - d.load_served_pct * 1.4} r={i === step ? 8 : 4} fill={i === step ? "#e11d48" : "#1677ff"}/>)}</svg>
      <p className="state">Representative IEEE-57 line outages: {current.representative_outaged_lines}. AC power flow: {current.converged ? "converged" : "not converged"}.</p>
    </section>
  );
}
