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

export const listNetworks = () => request('/networks')

export const loadNetwork = (id) =>
  request(`/networks/${id}/load`, { method: 'POST' })

export const applyContingency = (id, outages, name) =>
  request(`/networks/${id}/contingency`, {
    method: 'POST',
    body: JSON.stringify({ outages, name }),
  })

export const generatePlan = (id, outages, name) =>
  request(`/networks/${id}/restoration/plan`, {
    method: 'POST',
    body: JSON.stringify({ outages, name }),
  })
