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
export const getIntegrationEvents = () => request('/integration/events')
export const getIntegrationEvent = (id) => request(`/integration/events/${id}`)
export const generateIntegrationMappings = (profile = 'expected', ensembleSize = 30, seed = 7) =>
  request('/integration/map', {
    method: 'POST', body: JSON.stringify({ profile, ensemble_size: ensembleSize, seed }),
  })
export const getIntegrationEnsemble = (id) => request(`/integration/ensembles/${id}`)
export const runCustom = (scenario) =>
  request('/scenarios/custom', { method: 'POST', body: JSON.stringify(scenario) })
export const exportUrl = (id, file) => `${BASE}/export/${id}/${file}`
export const integrationImageUrl = (id) => `${BASE}/integration/events/${id}/image`
export const integrationTimelineImageUrl = (id, index, collection) =>
  `${BASE}/integration/events/${id}/timeline/${index}/image?collection=${encodeURIComponent(collection)}`
