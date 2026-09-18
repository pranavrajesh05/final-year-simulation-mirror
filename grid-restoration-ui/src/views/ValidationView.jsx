import { useEffect, useState } from 'react'
import { getSources, getValidation } from '../api.js'
import { ErrorBox, fmt, Loading, Pass, Section } from '../components.jsx'
import MLView from './MLView.jsx'

const TR135 = [
  ['§2.2 storms', 'Primary damaged vs secondary tripped lines; overload cascades', 'damaged/tripped states, protection cascade model'],
  ['§2.2 storms', 'ML for fast evaluation; boosted trees suit fixed topologies (GNN for varying ones)', 'XGBoost surrogate; GNN deferred to Phase 3'],
  ['§2.2 storms', 'AI for sequencing restoration to minimise downtime', 'sequential engine, energy-not-served metric'],
  ['§3.1 / §4', 'Data scarcity -> simulation-generated datasets; ML extrapolates poorly', 'seeded N-k ensemble, scenario-level split'],
  ['§3.4 PJM practice', 'Black-start units and cranking paths first; voltage checks each step', 'black-start filter, PJM-style baseline, AC gate'],
  ['§4 summary', 'Safety, interpretability, trust', 'physics verification of every action, per-step rationale'],
]

export default function ValidationView() {
  const [v, setV] = useState(null)
  const [s, setS] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    Promise.all([getValidation(), getSources()]).then(([a, b]) => { setV(a); setS(b) }).catch(setError)
  }, [])
  if (error) return <ErrorBox error={error} />
  if (!v || !s) return <Loading text="Loading validation report…" />
  const { V1, V2, V3, V4 } = v.checks

  return (
    <>
      <Section title="Electrical model validation" note={`Generated ${v.generated}. Script: scripts/validate_grid.py`}>
        <div className="check-grid">
          <div className="check">
            <div className="row between"><strong>V1 · Base case</strong><Pass ok={V1.passed} /></div>
            <p className="note">{V1.name}</p>
            <p>max |ΔVm| = <strong>{fmt.sci(V1.max_abs_dvm_pu)} pu</strong>, max |Δθ| = {fmt.sci(V1.max_abs_dva_deg)}°</p>
          </div>
          <div className="check">
            <div className="row between"><strong>V2 · OPF objective</strong><Pass ok={V2.passed} /></div>
            <p className="note">{V2.name}</p>
            <p>published <strong>{V2.published_usd_per_h.toLocaleString()} $/h</strong>, computed {V2.computed_usd_per_h.toLocaleString()} $/h
              (rel. error {fmt.sci(V2.relative_error)}); OPF voltages {fmt.num(V2.opf_vmin_pu, 3)}–{fmt.num(V2.opf_vmax_pu, 3)} pu</p>
          </div>
          <div className="check">
            <div className="row between"><strong>V3 · N-1 sweep</strong><Pass ok={V3.passed} /></div>
            <p className="note">{V3.name}</p>
            <p>{V3.cases} branch outages; both converged {V3.both_converged}; max |ΔVm| = <strong>{fmt.sci(V3.max_abs_dvm_pu)} pu</strong></p>
            {V3.convergence_disagreements?.length > 0 && (
              <p className="note">Convergence differs on {V3.convergence_disagreements.map((r) => `branch ${r.branch} (B${r.from}–B${r.to}): PYPOWER ${r.pypower_converged ? 'converged' : 'diverged'}, pandapower ${r.pandapower_converged ? 'converged' : 'diverged'}`).join('; ')}.</p>
            )}
          </div>
          <div className="check">
            <div className="row between"><strong>V4 · PFΔ benchmark</strong><Pass ok={V4.passed} /></div>
            <p className="note">{V4.name}</p>
            {V4.available ? (
              <table className="compact">
                <thead><tr><th>Type</th><th>Samples</th><th>Outages (br/gen)</th><th>Converged</th><th>max |ΔVm|</th><th>mean |ΔVm|</th></tr></thead>
                <tbody>{Object.entries(V4.by_type).map(([t, r]) => (
                  <tr key={t}><td>{t.toUpperCase()}</td><td>{r.samples}</td><td>{r.outages_in_samples.branch}/{r.outages_in_samples.gen}</td>
                    <td>{r.pandapower_converged}</td><td>{fmt.sci(r.pandapower_max_abs_dvm_pu)}</td><td>{fmt.sci(r.pandapower_mean_abs_dvm_pu)}</td></tr>
                ))}</tbody>
              </table>
            ) : <p className="note">{V4.note}</p>}
            {V4.available && Object.entries(V4.by_type).some(([, r]) => r.nonconverged?.length) && (
              <p className="note">Not converged (Newton-Raphson): {Object.entries(V4.by_type).flatMap(([t, r]) => (r.nonconverged || []).map((n) =>
                `${t} ${n.sample} (published Vmin ${n.published_vmin_pu} pu, PYPOWER ${n.pypower_converged ? 'converged' : 'also diverged'})`)).join('; ')}.
                PFΔ deliberately includes near-voltage-collapse instances solved with Ipopt.</p>
            )}
          </div>
        </div>
      </Section>

      <MLView />

      <Section title="Data sources">
        <div className="table-wrap">
          <table className="compact">
            <thead><tr><th>Role</th><th>Dataset</th><th>License</th><th>Citation</th></tr></thead>
            <tbody>{s.sources.map((x) => (
              <tr key={x.id}>
                <td><strong>{x.role}</strong></td>
                <td>{x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.dataset}</a> : x.dataset}
                  {x.sha256 && <div className="note small mono">sha256 {x.sha256.slice(0, 16)}…</div>}</td>
                <td>{x.license}</td>
                <td className="note">{x.citation}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </Section>

      <div className="two-col">
        <Section title="Modelling assumptions (reported, tunable)">
          <table className="compact">
            <tbody>{s.assumptions.map((a) => (
              <tr key={a.parameter}><td className="mono">{a.parameter}</td><td>{typeof a.value === 'object' ? JSON.stringify(a.value) : String(a.value)}</td><td className="note">{a.meaning}</td></tr>
            ))}</tbody>
          </table>
        </Section>
        <Section title="IEEE PES TR-135 insights → design">
          <table className="compact">
            <tbody>{TR135.map(([sec, insight, impl]) => (
              <tr key={insight}><td className="note">{sec}</td><td>{insight}</td><td className="note">{impl}</td></tr>
            ))}</tbody>
          </table>
        </Section>
      </div>
    </>
  )
}
