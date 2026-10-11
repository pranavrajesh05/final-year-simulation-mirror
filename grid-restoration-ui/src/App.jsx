import { useEffect, useState } from 'react'
import { getNetwork, getOverview, getResults } from './api.js'
import { ErrorBox, Loading, Pass } from './components.jsx'
import ScenarioView from './views/ScenarioView.jsx'
import PlanView from './views/PlanView.jsx'
import CompareView from './views/CompareView.jsx'
import ValidationView from './views/ValidationView.jsx'
import IntegrationView from './views/IntegrationView.jsx'

const TABS = [
  { id: 'integration', label: '0 · Geo → grid integration', blocks: 'Evidence & mapping' },
  { id: 'scenario', label: '1 · Contingency & damage', blocks: 'Blocks 4–5' },
  { id: 'plan', label: '2 · Restoration plan', blocks: 'Blocks 6–10' },
  { id: 'compare', label: '3 · Policy comparison', blocks: 'Benchmark' },
  { id: 'validation', label: '4 · Validation, data & ML', blocks: 'Credibility' },
]

export default function App() {
  const [tab, setTab] = useState('integration')
  const [overview, setOverview] = useState(null)
  const [network, setNetwork] = useState(null)
  const [scenarioId, setScenarioId] = useState('S6')
  const [results, setResults] = useState({})
  const [loadingId, setLoadingId] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    Promise.all([getOverview(), getNetwork()])
      .then(([o, n]) => { setOverview(o); setNetwork(n) })
      .catch(setError)
  }, [])

  useEffect(() => {
    if (!scenarioId || results[scenarioId]) return
    setLoadingId(scenarioId)
    getResults(scenarioId)
      .then((r) => setResults((prev) => ({ ...prev, [scenarioId]: r })))
      .catch(setError)
      .finally(() => setLoadingId(null))
  }, [scenarioId, results])

  const result = results[scenarioId]
  const addCustom = (r) => {
    setResults((prev) => ({ ...prev, [r.scenario.id]: r }))
    setOverview((o) => ({
      ...o,
      scenarios: [...o.scenarios.filter((s) => s.id !== r.scenario.id),
        { id: r.scenario.id, name: r.scenario.name, description: r.scenario.description, source: r.scenario.source,
          n_contingencies: r.scenario.contingencies.length }],
    }))
    setScenarioId(r.scenario.id)
  }

  return (
    <>
      <header className="app-header">
        <div>
          <div className="eyebrow">AI-guided post-flood power grid restoration · decision support</div>
          <h1>Restoration Planner</h1>
          <p className="subtitle">
            IEEE 57-bus benchmark (PGLib-OPF) · Kerala 2018 flood use case (illustrative mapping, not the KSEB network) ·
            AI proposes, AC power flow verifies
          </p>
        </div>
        {overview?.validation && (
          <div className="header-checks">
            {Object.entries(overview.validation).map(([k, v]) => (
              <span key={k} title={v.name}>{k} <Pass ok={v.passed} /></span>
            ))}
          </div>
        )}
      </header>

      <nav className="tabs">
        {TABS.map((t) => (
          <button key={t.id} className={tab === t.id ? 'tab active' : 'tab'} onClick={() => setTab(t.id)}>
            <span>{t.label}</span><small>{t.blocks}</small>
          </button>
        ))}
      </nav>

      <ErrorBox error={error} />
      {!overview || !network ? <Loading text="Connecting to simulation backend…" /> : (
        <>
          {tab === 'scenario' && (
            <ScenarioView overview={overview} network={network} scenarioId={scenarioId} setScenarioId={setScenarioId}
              result={result} loading={loadingId === scenarioId} onCustom={addCustom} />
          )}
          {tab === 'integration' && (
            <IntegrationView network={network} onCustom={addCustom} />
          )}
          {tab === 'plan' && (result ? <PlanView result={result} network={network} scenarioId={scenarioId} />
            : <Loading text={`Computing restoration plans for ${scenarioId}…`} />)}
          {tab === 'compare' && (result ? <CompareView result={result} />
            : <Loading text={`Computing restoration plans for ${scenarioId}…`} />)}
          {tab === 'validation' && <ValidationView />}
        </>
      )}
      <footer className="note footer">
        Every restoration step shown is committed only after a full AC power flow confirms voltage, thermal, generator and
        connectivity limits. Repair durations: RTS-GMLC. Network: PGLib-OPF v23.07. Validation: PYPOWER, PGLib baseline, PFΔ.
      </footer>
    </>
  )
}
