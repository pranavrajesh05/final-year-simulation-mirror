const BASE = '/api'

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const body = await res.text().catch(() => '')
    throw new Error(`${res.status} ${body}`)
  }
  return res.json()
}

export const getOverview = () => request('/overview')
export const getNetwork = () => request('/network')
export const getScenario = (id) => request(`/scenarios/${id}`)
export const getResults = (id, refresh = false) => request(`/scenarios/${id}/results${refresh ? '?refresh=true' : ''}`)
export const getCandidates = (id) => request(`/scenarios/${id}/candidates`)
export const getValidation = () => request('/validation')
export const getMlMetrics = () => request('/ml/metrics')
export const getSources = () => request('/sources')
export const runCustom = (scenario) =>
  request('/scenarios/custom', { method: 'POST', body: JSON.stringify(scenario) })
export const exportUrl = (id, file) => `${BASE}/export/${id}/${file}`
