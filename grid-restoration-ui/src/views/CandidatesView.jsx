import { useEffect, useState } from 'react'
import { getCandidates } from '../api.js'
import { Badge, ErrorBox, fmt, Loading, Section } from '../components.jsx'

export default function CandidatesView({ scenarioId }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [sortBy, setSortBy] = useState('ml_rank')

  useEffect(() => {
    setData(null)
    setError(null)
    getCandidates(scenarioId).then(setData).catch(setError)
  }, [scenarioId])

  if (error) return <ErrorBox error={error} />
  if (!data) return <Loading text={`Generating and evaluating candidate actions for ${scenarioId}…`} />

  const hasMl = data.candidates.some((c) => c.ml)
  const key = hasMl ? sortBy : 'ac_rank'
  const rows = [...data.candidates].sort((a, b) => a[key] - b[key])
  const k = data.top_k
  const acBest = data.candidates.filter((c) => c.ac.feasible).sort((a, b) => b.ac.score.S - a.ac.score.S)[0]
  const mlTop = hasMl ? data.candidates.filter((c) => c.ml_rank <= k) : []

  return (
    <>
      <Section title={`First decision at the damaged state of ${scenarioId}`}
        note="Block 6 generates switching actions and filters them by topology, equipment availability and black-start capability. Block 7 predicts each outcome in milliseconds; block 8 ranks by S(a); block 9 verifies with AC power flow. Here every candidate is also simulated so predictions can be compared with physics.">
        <div className="metric-grid">
          <div className="metric"><div className="label">Feasible candidates</div><div className="value">{data.candidates.length}</div></div>
          <div className="metric"><div className="label">Filtered out</div><div className="value">{data.filtered.length}</div></div>
          <div className="metric"><div className="label">Crew repair jobs</div><div className="value">{data.repairs.length}</div></div>
          <div className="metric"><div className="label">AC-feasible</div><div className="value">{data.candidates.filter((c) => c.ac.feasible).length}</div></div>
          {hasMl && acBest && (
            <div className="metric"><div className="label">AC-best in ML top-{k}?</div>
              <div className="value">{mlTop.some((c) => c.action.id === acBest.action.id) ? 'yes' : 'no'}</div></div>
          )}
        </div>
      </Section>

      <Section title="Candidate actions: ML prediction vs AC power-flow truth"
        right={hasMl && (
          <div className="row">
            <span className="note">sort by</span>
            <select value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
              <option value="ml_rank">ML rank</option>
              <option value="ac_rank">AC rank</option>
            </select>
          </div>
        )}>
        <div className="table-wrap">
          <table className="compact">
            <thead>
              <tr>
                <th>Action</th>
                {hasMl && <><th>ML rank</th><th>ML S(a)</th><th>ML ΔMW</th><th>P(feasible)</th></>}
                <th>AC rank</th><th>AC S(a)</th><th>AC ΔMW</th><th>AC Vmin</th><th>Physics gate</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const dMw = c.ac.served_mw - data.state.served_mw
                return (
                  <tr key={c.action.id} className={hasMl && c.ml_rank <= k ? 'topk' : ''}>
                    <td>{c.action.label}<div className="note small">{c.action.kind} · {c.action.duration_h} h</div></td>
                    {hasMl && (
                      <>
                        <td>{c.ml_rank}{c.ml_rank <= k && <Badge tone="info">top-{k}</Badge>}</td>
                        <td>{fmt.num(c.ml.S, 4)}</td>
                        <td>{fmt.num(c.ml.dL_mw, 1)}</td>
                        <td>{fmt.num(c.ml.p_feasible, 2)}</td>
                      </>
                    )}
                    <td>{c.ac_rank}</td>
                    <td>{fmt.num(c.ac.score.S, 4)}</td>
                    <td>{fmt.num(dMw, 1)}</td>
                    <td>{fmt.pu(c.ac.vmin_pu)}</td>
                    <td>{c.ac.feasible ? <Badge tone="good">accept</Badge>
                      : <><Badge tone="bad">reject</Badge><div className="note small">{c.ac.reasons.join('; ')}</div></>}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Section>

      <div className="two-col">
        <Section title="Filtered by constraints (block 6)">
          {data.filtered.length === 0 ? <p className="note">No actions filtered at this state.</p> : (
            <table className="compact">
              <tbody>{data.filtered.map((f) => (
                <tr key={f.id}><td><strong>{f.label}</strong><div className="note small">{f.kind}</div></td><td className="note">{f.reason}</td></tr>
              ))}</tbody>
            </table>
          )}
        </Section>
        <Section title="Repair jobs awaiting crews">
          {data.repairs.length === 0 ? <p className="note">No damaged components need repair.</p> : (
            <table className="compact">
              <tbody>{data.repairs.map((r) => (
                <tr key={r.id}><td>{r.label}</td><td>{fmt.h(r.duration_h)}</td></tr>
              ))}</tbody>
            </table>
          )}
          <p className="note">Repair times: RTS-GMLC class medians (lines 11 h, transformers 768 h, units by type); flooded substations 72 h (assumption).</p>
        </Section>
      </div>
    </>
  )
}
