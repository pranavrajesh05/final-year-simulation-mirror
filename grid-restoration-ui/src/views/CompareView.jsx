import { useState } from 'react'
import { exportUrl } from '../api.js'
import { Bars, policyCurveSeries, StepChart } from '../charts.jsx'
import { Badge, fmt, POLICY_COLOR, POLICY_LABEL, Section } from '../components.jsx'

export default function CompareView({ result }) {
  const [axis, setAxis] = useState('time')
  const comp = result.comparison
  const total = result.damage.damaged_state.total_load_mw
  const rows = comp.rows
  const sid = result.scenario.id
  const hybrid = rows.find((r) => r.policy === 'hybrid_ml')

  return (
    <>
      <Section title={`Policy comparison · ${sid}`}
        note={`All policies use the same candidate generator, the same critical-load-first rule and the same AC physics gate; they differ only in how the remaining candidates are ranked. ENS is integrated over a common ${fmt.h(comp.horizon_h)} horizon.`}
        right={<a className="button-link" href={exportUrl(sid, 'comparison.csv')}>CSV</a>}>
        {hybrid && (
          <div className="headline">
            Hybrid ML used <strong>{hybrid.ac_solves}</strong> AC solves vs <strong>{rows.find((r) => r.policy === 'ac_only')?.ac_solves}</strong> for AC-only
            ({hybrid.ac_solve_reduction_pct}% fewer, {hybrid.speedup_vs_ac_only}× faster wall time), with ENS {hybrid.ens_vs_ac_only_pct >= 0 ? '+' : ''}{hybrid.ens_vs_ac_only_pct}% vs AC-only
            and {hybrid.same_action_same_step_pct}% identical step-by-step actions.
          </div>
        )}
        <div className="table-wrap">
          <table className="compact">
            <thead>
              <tr><th>Policy</th><th>Final served</th><th>Critical</th><th>6 h</th><th>24 h</th><th>72 h</th><th>Steps</th>
                <th>ENS (MWh)</th><th>t 95%</th><th>AC solves</th><th>Wall (s)</th><th>ENS vs AC-only</th><th>AC reduction</th><th>Speedup</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.policy}>
                  <td><span className="dot" style={{ background: POLICY_COLOR[r.policy] }} />{POLICY_LABEL[r.policy] || r.policy}
                    {comp.lowest_ens_policy === r.policy && <Badge tone="good">lowest ENS</Badge>}</td>
                  <td>{fmt.pct(r.final_served_pct)}
                    {r.unserved_at_end_mw > 0.5 && <div className="note small">{fmt.mw(r.unserved_at_end_mw)} unserved</div>}</td>
                  <td>{fmt.pct(r.critical_served_pct)}</td>
                  <td>{fmt.pct(r.served_pct_at_6h, 0)}</td>
                  <td>{fmt.pct(r.served_pct_at_24h, 0)}</td>
                  <td>{fmt.pct(r.served_pct_at_72h, 0)}</td>
                  <td>{r.restoration_steps}</td>
                  <td>{fmt.num(r.ens_mwh, 0)}</td>
                  <td>{fmt.h(r.time_to_95pct_h)}</td>
                  <td>{r.ac_solves}</td>
                  <td>{fmt.num(r.wall_time_s, 1)}</td>
                  <td>{r.ens_vs_ac_only_pct != null ? `${r.ens_vs_ac_only_pct >= 0 ? '+' : ''}${r.ens_vs_ac_only_pct}%` : 'reference'}</td>
                  <td>{r.ac_solve_reduction_pct != null ? `${r.ac_solve_reduction_pct}%` : '—'}</td>
                  <td>{r.speedup_vs_ac_only != null ? `${r.speedup_vs_ac_only}×` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Recovery curves"
        right={(
          <select value={axis} onChange={(e) => setAxis(e.target.value)}>
            <option value="time">vs time (hours)</option>
            <option value="step">vs restoration step</option>
          </select>
        )}>
        <StepChart series={policyCurveSeries(result.plans, comp.horizon_h, total, axis === 'step')}
          xLabel={axis === 'step' ? 'restoration step' : 'hours after damage'} logX={axis === 'time' && comp.horizon_h > 72} height={300} />
      </Section>

      <div className="two-col">
        <Section title="Energy not served (lower is better)">
          <Bars rows={rows} value={(r) => r.ens_mwh} label={(r) => POLICY_LABEL[r.policy]} format={(v) => `${v.toFixed(0)} MWh`}
            color={(r) => POLICY_COLOR[r.policy]} />
        </Section>
        <Section title="Computation: AC power-flow solves">
          <Bars rows={rows} value={(r) => r.ac_solves} label={(r) => POLICY_LABEL[r.policy]} format={(v) => `${v}`}
            color={(r) => POLICY_COLOR[r.policy]} />
        </Section>
      </div>
    </>
  )
}
