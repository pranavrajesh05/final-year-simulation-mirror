import { useEffect, useMemo, useState } from 'react'
import L from 'leaflet'
import { CircleMarker, GeoJSON, ImageOverlay, LayersControl, MapContainer, ScaleControl, TileLayer, Tooltip, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import NetworkGraph from '../NetworkGraph.jsx'
import { Badge, ErrorBox, Loading, Metric, Section } from '../components.jsx'
import {
  generateIntegrationMappings, getIntegrationEnsemble, getIntegrationEvent, getIntegrationEvents,
  integrationImageUrl, integrationTimelineImageUrl, runCustom,
} from '../api.js'

function boundsFromBbox([west, south, east, north]) {
  return [[south, west], [north, east]]
}

function FitRegion({ bbox, selectedFeatures, focusSelection, viewKey }) {
  const map = useMap()
  useEffect(() => {
    map.invalidateSize()
    const selection = focusSelection && selectedFeatures?.length
      ? L.geoJSON({ type: 'FeatureCollection', features: selectedFeatures }).getBounds()
      : null
    const target = selection?.isValid() ? selection.pad(0.35) : boundsFromBbox(bbox)
    map.fitBounds(target, { padding: [42, 42], animate: true, duration: 0.75, maxZoom: selection?.isValid() ? 15 : 12 })
  }, [bbox, selectedFeatures, focusSelection, map, viewKey])
  return null
}

function GeoEvidenceMap({ eventId, observationIndex, payload, region, selectedIds, onSelect, sentinelOverlay, mappingLinks, focusSelection }) {
  const localBbox = payload.exposure.metadata.bbox
  const flood = payload.flood_overview || payload.flood
  const evidenceBounds = flood?.features?.length ? L.geoJSON(flood).getBounds() : null
  const evidenceCenter = evidenceBounds?.isValid() ? evidenceBounds.getCenter() : null
  const selectedKey = selectedIds.join('|')
  const selectedFeatures = payload.exposure.features.filter((feature) => selectedIds.includes(feature.properties?.asset_id))
  const linkByAsset = Object.fromEntries((mappingLinks || []).map((link) => [link.sourceId, link]))
  const mappingKey = (mappingLinks || []).map((link) => `${link.sourceId}:${link.proxyId}:${link.state}`).join('|')
  const assetStyle = (feature) => {
    const props = feature.properties || {}
    const selected = selectedIds.includes(props.asset_id)
    const direct = props.exact_flood_intersection
    const state = linkByAsset[props.asset_id]?.state
    const mappedColor = state === 'out' ? '#ff4f68' : state === 'restored' ? '#37c48c' : state === 'derated' ? '#ffb52e' : '#35d6ff'
    return {
      color: selected ? mappedColor : direct ? '#ffb52e' : '#8992a6',
      weight: selected ? 9 : direct ? 4 : 2,
      opacity: selected ? 1 : direct ? .95 : .72,
      dashArray: selected ? '3 7' : null,
      lineCap: 'round',
      fillColor: selected ? '#35d6ff' : direct ? '#ffb52e' : '#8992a6',
      fillOpacity: selected ? .9 : .7,
    }
  }
  const bindAsset = (feature, layer) => {
    const props = feature.properties || {}
    const link = linkByAsset[props.asset_id]
    const label = link ? `${link.order}. REAL ${String(props.asset_id).split('.').pop()} → IEEE L${link.proxyId}` : `${props.asset_role || 'asset'} · ${String(props.asset_id || '').split('.').pop()}`
    layer.bindTooltip(label, link ? { permanent: true, direction: 'top', className: `mapping-map-label state-${link.state}` } : { sticky: true })
    layer.bindPopup(`<strong>${props.asset_role || 'asset'}</strong><br>${props.evidence_class || 'context'}<br>Distance to flood: ${props.distance_to_flood_m ?? '—'} m`)
    layer.on('click', () => onSelect(props.asset_id))
  }
  return <div className="geo-map-shell">
    <MapContainer key={eventId} className="geo-leaflet-map" bounds={boundsFromBbox(region.bbox)} zoomControl preferCanvas>
      <FitRegion bbox={region.bbox} selectedFeatures={selectedFeatures} focusSelection={focusSelection}
        viewKey={`${eventId}-${observationIndex}-${region.id}-${selectedKey}`} />
      <LayersControl position="topright">
        <LayersControl.BaseLayer checked name="Street map">
          <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19} />
        </LayersControl.BaseLayer>
        <LayersControl.BaseLayer name="Dark map">
          <TileLayer attribution='&copy; OpenStreetMap &copy; CARTO' url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png" maxZoom={20} />
        </LayersControl.BaseLayer>
        {sentinelOverlay && <LayersControl.Overlay checked name={sentinelOverlay.label}>
          <ImageOverlay key={sentinelOverlay.url} url={sentinelOverlay.url}
            bounds={boundsFromBbox(payload.manifest.bbox)} opacity={.68} />
        </LayersControl.Overlay>}
        <LayersControl.Overlay checked name="NRSC flood polygons">
          <GeoJSON key={`flood-${eventId}-${observationIndex}`} data={flood}
            style={{ color: '#4be2ff', weight: 1.8, fillColor: '#00b8e6', fillOpacity: .42 }} />
        </LayersControl.Overlay>
        <LayersControl.Overlay checked name="Electrical assets">
          <GeoJSON key={`assets-${selectedKey}-${mappingKey}`} data={payload.exposure} style={assetStyle} onEachFeature={bindAsset}
            pointToLayer={(feature, latlng) => L.circleMarker(latlng, { ...assetStyle(feature), radius: selectedIds.includes(feature.properties?.asset_id) ? 8 : 5 })} />
        </LayersControl.Overlay>
        {payload.exposure.features.length > 0 && <LayersControl.Overlay name="SAR / H3 evidence image (Eloor)">
          <ImageOverlay url={integrationImageUrl(eventId)} bounds={boundsFromBbox(localBbox)} opacity={.52} />
        </LayersControl.Overlay>}
      </LayersControl>
      {evidenceCenter && <CircleMarker center={evidenceCenter} radius={8}
        pathOptions={{ color: '#fff', weight: 2, fillColor: '#ff4f68', fillOpacity: 1, className: 'impact-focus-marker' }}>
        <Tooltip permanent direction="top" offset={[0, -8]}>Impact area · {flood.features.length} polygons</Tooltip>
      </CircleMarker>}
      <ScaleControl imperial={false} />
    </MapContainer>
    <div className="geo-map-legend">
      <span><i className="swatch flood" />Observed flood</span>
      <span><i className="swatch exposed" />Exact exposed line</span>
      <span><i className="swatch context" />Context asset</span>
      <span><i className="swatch selected" />Selected</span>
      {mappingLinks?.length > 0 && <span><i className="swatch mapped" />Mapped source (status follows proxy)</span>}
    </div>
  </div>
}

function UncertaintyBand({ label, values, unit = '' }) {
  if (!values) return null
  const max = Math.max(values.p90, values.p50, values.p10, 1e-9)
  const x = (value) => 14 + 272 * value / max
  return <div className="uncertainty-row">
    <strong>{label}</strong>
    <svg viewBox="0 0 300 42" aria-label={`${label} P10 ${values.p10}, median ${values.p50}, P90 ${values.p90}`}>
      <line x1={x(values.p10)} y1="18" x2={x(values.p90)} y2="18" className="uncertainty-range" />
      <circle cx={x(values.p10)} cy="18" r="4" className="uncertainty-end" />
      <circle cx={x(values.p90)} cy="18" r="4" className="uncertainty-end" />
      <circle cx={x(values.p50)} cy="18" r="6" className="uncertainty-median" />
      <text x="8" y="38">P10 {values.p10}{unit}</text>
      <text x="112" y="38">P50 {values.p50}{unit}</text>
      <text x="218" y="38">P90 {values.p90}{unit}</text>
    </svg>
  </div>
}

const PROFILE_ASSUMPTIONS = {
  conservative: [
    { asset: 'Exposed corridor 1', state: 'OUT' },
    { asset: 'Exposed corridor 2', state: 'UNCHANGED' },
  ],
  expected: [
    { asset: 'Exposed corridor 1', state: 'OUT' },
    { asset: 'Exposed corridor 2', state: 'DERATED 30%' },
  ],
  severe: [
    { asset: 'Exposed corridor 1', state: 'OUT' },
    { asset: 'Exposed corridor 2', state: 'OUT' },
  ],
}

export default function IntegrationView({ network, onCustom }) {
  const [events, setEvents] = useState(null)
  const [payload, setPayload] = useState(null)
  const [eventId, setEventId] = useState(null)
  const [observationIndex, setObservationIndex] = useState(0)
  const [sentinelCollection, setSentinelCollection] = useState('sentinel-1-grd')
  const [sentinelIndex, setSentinelIndex] = useState(0)
  const [profile, setProfile] = useState('expected')
  const [batch, setBatch] = useState(null)
  const [mappingIndex, setMappingIndex] = useState(0)
  const [selectedAsset, setSelectedAsset] = useState(null)
  const [simulated, setSimulated] = useState(null)
  const [ensemble, setEnsemble] = useState(null)
  const [regionId, setRegionId] = useState('eloor')
  const [recoveryIndex, setRecoveryIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [mapFocus, setMapFocus] = useState('region')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    getIntegrationEvents().then((items) => {
      setEvents(items)
      setEventId(items[0].event_id)
      return getIntegrationEvent(items[0].event_id)
    }).then(setPayload).catch(setError)
  }, [])

  const mapping = batch?.mappings?.[mappingIndex]
  const isRepresentative = Boolean(mapping && ensemble?.representative_mapping_index === mapping.mapping_index)
  const sourceIds = mapping?.source_asset_ids || (selectedAsset ? [selectedAsset] : [])
  const highlights = mapping?.proxy_line_ids?.map((id) => `line:${id}`) || []
  const selectedFeature = payload?.exposure.features.find(
    (feature) => feature.properties.asset_id === (selectedAsset || sourceIds[0]),
  )
  const summary = events?.find((item) => item.event_id === eventId) || events?.[0]
  const regions = summary?.regions || []
  const region = regions.find((item) => item.id === regionId) || regions[0]
  const displayPayload = useMemo(() => {
    const observation = payload?.timeline?.[observationIndex]
    return observation ? { ...payload, flood: observation.geojson, flood_overview: observation.geojson } : payload
  }, [payload, observationIndex])
  const exposureInventory = useMemo(() => {
    const features = payload?.exposure?.features || []
    const exact = features.filter((feature) => feature.properties?.exact_flood_intersection)
    const count = (items, roles) => items.filter((feature) => roles.includes(feature.properties?.asset_role)).length
    const nearest = (roles) => features
      .filter((feature) => roles.includes(feature.properties?.asset_role) && !feature.properties?.exact_flood_intersection)
      .sort((a, b) => (a.properties.distance_to_flood_m ?? Infinity) - (b.properties.distance_to_flood_m ?? Infinity))[0]
    return {
      exactTotal: exact.length,
      lines: count(exact, ['transmission_line']),
      substations: count(exact, ['substation']),
      transformers: count(exact, ['distribution_transformer', 'power_transformer']),
      nearestSubstation: nearest(['substation']),
      nearestTransformer: nearest(['distribution_transformer', 'power_transformer']),
    }
  }, [payload])
  const sentinelRows = payload?.manifest?.sentinel?.[sentinelCollection] || []
  const sentinelOverlay = sentinelRows.length ? {
    url: integrationTimelineImageUrl(summary.event_id, sentinelIndex, sentinelCollection),
    label: `${sentinelCollection === 'sentinel-1-grd' ? 'Sentinel-1 SAR' : 'Sentinel-2 optical'} · ${sentinelRows[sentinelIndex]?.date}`,
  } : null
  const recoveryStages = useMemo(() => {
    if (!simulated) return []
    const plan = simulated.plans?.hybrid_ml || Object.values(simulated.plans || {})[0]
    return [
      { label: 'Damage state', time: 0, snapshot: simulated.damage.snapshot, state: simulated.damage.damaged_state },
      ...(plan?.steps || []).map((step) => ({
        label: step.action?.label || `Restoration step ${step.step}`,
        time: step.t_end_h,
        snapshot: step.snapshot,
        state: step.state,
      })),
    ]
  }, [simulated])
  const activeRecovery = recoveryStages[recoveryIndex]
  const proxyState = (proxyId) => {
    const line = activeRecovery?.snapshot?.lines?.find((item) => item.id === proxyId)
      || simulated?.damage?.snapshot?.lines?.find((item) => item.id === proxyId)
    if (!line) {
      const planned = mapping?.scenario?.contingencies?.find((item) => item.id === proxyId)
      return planned?.status === 'out' ? 'out' : planned?.status === 'derated' ? 'derated' : mapping ? 'selected' : null
    }
    if (!line.in_service) return 'out'
    const initiallyOut = simulated?.damage?.snapshot?.lines?.find((item) => item.id === proxyId)?.in_service === false
    return initiallyOut ? 'restored' : 'derated'
  }
  const mappingLinks = mapping ? mapping.source_asset_ids.map((sourceId, index) => ({
    order: index + 1,
    sourceId,
    proxyId: mapping.proxy_line_ids[index],
    descriptor: mapping.proxy_descriptors?.[index],
    state: proxyState(mapping.proxy_line_ids[index]),
  })) : []

  useEffect(() => {
    if (!playing || recoveryStages.length < 2) return undefined
    const timer = window.setInterval(() => {
      setRecoveryIndex((current) => {
        if (current >= recoveryStages.length - 1) { setPlaying(false); return current }
        return current + 1
      })
    }, 1100)
    return () => window.clearInterval(timer)
  }, [playing, recoveryStages.length])

  async function generate() {
    setBusy(true); setError(null); setSimulated(null); setEnsemble(null)
    try {
      const generated = await generateIntegrationMappings(profile, 30, 7)
      setBatch(generated)
      setMapFocus('mapping')
      try {
        const summary = await getIntegrationEnsemble(generated.batch_id)
        setEnsemble(summary)
        const representative = generated.mappings.findIndex(
          (item) => item.mapping_index === summary.representative_mapping_index,
        )
        setMappingIndex(Math.max(0, representative))
      } catch {
        setMappingIndex(0)
      }
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  function changeProfile(nextProfile) {
    setProfile(nextProfile)
    setBatch(null); setEnsemble(null); setSimulated(null); setMappingIndex(0)
    setRecoveryIndex(0); setPlaying(false); setSelectedAsset(null); setMapFocus('region')
  }

  async function selectEvent(nextId) {
    setBusy(true); setError(null); setBatch(null); setEnsemble(null); setSimulated(null); setObservationIndex(0); setSentinelIndex(0)
    try {
      const next = events.find((item) => item.event_id === nextId)
      const data = await getIntegrationEvent(nextId)
      const preferredRegion = next.regions?.find((item) => item.simulation_ready) || next.regions?.[0]
      setEventId(nextId); setPayload(data); setRegionId(preferredRegion?.id || 'event_extent'); setSelectedAsset(null); setMapFocus('region')
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  async function simulate() {
    if (!mapping) return
    setBusy(true); setError(null)
    try {
      const result = await runCustom(mapping.scenario)
      setSimulated(result); setRecoveryIndex(0); setPlaying(false); onCustom(result)
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  if (!events || !payload) return <Loading text="Loading geographic evidence…" />
  return (
    <>
      <Section title="Real exposure → benchmark consequence"
        note="Exact Kerala geometries provide exposure evidence. IEEE-57 components are reproducible proxies, not physical KSEB identities.">
        <div className="metric-grid tight">
          <Metric label="Mapped assets" value={summary.assets_total} />
          <Metric label="Scenario eligible" value={summary.eligible_assets} tone="warn" />
          <Metric label="Direct transformers" value={summary.direct_transformer_count} />
          <Metric label="Mapping seed" value="7" sub="deterministic" />
        </div>
      </Section>

      <div className="integration-map-layout">
        <Section title="Interactive disaster evidence map" note="Pan, wheel/pinch zoom, click assets, or switch map layers from the top-right control.">
          <div className="map-toolbar">
            <label>Disaster event&nbsp;
              <select value={eventId} onChange={(event) => selectEvent(event.target.value)} disabled={busy}>
                {events.map((item) => <option value={item.event_id} key={item.event_id}>{item.name || item.event_id}</option>)}
              </select>
            </label>
            <label>Region / viewport&nbsp;
              <select value={regionId} onChange={(event) => { setRegionId(event.target.value); setMapFocus('region') }}>
                {regions.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
              </select>
            </label>
            <Badge tone={region.simulation_ready ? 'good' : 'warn'}>
              {region.simulation_ready ? 'SIMULATION-READY' : 'EVIDENCE VIEW ONLY'}
            </Badge>
            {mapping && <button className="focus-mapping-button" onClick={() => setMapFocus('mapping')}>⌖ Focus mapped assets</button>}
          </div>
          {payload.timeline?.length > 0 && <div className="observation-timeline">
            <strong>Observed NRSC flood timeline</strong>
            <input type="range" min="0" max={payload.timeline.length - 1} value={observationIndex}
              aria-label="NRSC observation time" onChange={(event) => setObservationIndex(Number(event.target.value))} />
            <span>{payload.timeline[observationIndex]?.timestamp} · {payload.timeline[observationIndex]?.features} polygons</span>
          </div>}
          {sentinelRows.length > 0 && <div className="sentinel-timeline">
            <label>Satellite layer&nbsp;
              <select value={sentinelCollection} onChange={(event) => { setSentinelCollection(event.target.value); setSentinelIndex(0) }}>
                <option value="sentinel-1-grd">Sentinel-1 SAR</option>
                <option value="sentinel-2-l2a">Sentinel-2 optical</option>
              </select>
            </label>
            <input type="range" min="0" max={sentinelRows.length - 1} value={sentinelIndex}
              aria-label="Sentinel acquisition date" onChange={(event) => setSentinelIndex(Number(event.target.value))} />
            <strong>{sentinelRows[sentinelIndex]?.date}</strong>
          </div>}
          <GeoEvidenceMap eventId={summary.event_id} observationIndex={observationIndex}
            payload={displayPayload} region={region} sentinelOverlay={sentinelOverlay}
            selectedIds={sourceIds} mappingLinks={mappingLinks} focusSelection={mapFocus === 'mapping'}
            onSelect={(assetId) => { setSelectedAsset(assetId); setMapFocus('mapping') }} />
          <div className="exposure-inventory">
            <div className="exposure-inventory-head">
              <strong>Flood intersection result</strong>
              <Badge tone={exposureInventory.exactTotal ? 'warn' : ''}>{exposureInventory.exactTotal} exact overlaps</Badge>
            </div>
            <div className="exposure-counts">
              <span><b>{exposureInventory.lines}</b> transmission lines</span>
              <span><b>{exposureInventory.substations}</b> substations</span>
              <span><b>{exposureInventory.transformers}</b> transformers</span>
            </div>
            <p>
              Blue polygons are observed flood. Thick numbered corridors are the only assets whose exact geometry intersects it.
              {exposureInventory.nearestSubstation && ` Nearest contextual substation is ${Math.round(exposureInventory.nearestSubstation.properties.distance_to_flood_m)} m away.`}
              {exposureInventory.nearestTransformer && ` Nearest transformer record is ${(exposureInventory.nearestTransformer.properties.distance_to_flood_m / 1000).toFixed(1)} km away.`}
            </p>
          </div>
          {!region.simulation_ready && <p className="note">
            Flood polygons are available here, but asset-level grid evidence has not yet been ingested for this viewport.
            Choose Eloor / Kochi to run the defensible GIS → IEEE-57 transfer.
          </p>}
          {selectedFeature && <p className="note mono">
            {selectedFeature.properties.asset_id}<br />
            {selectedFeature.properties.asset_role} · {selectedFeature.properties.evidence_class} ·
            distance {selectedFeature.properties.distance_to_flood_m} m
          </p>}
          {mapping && <div className="map-link-status">
            <strong>Map interpretation</strong>
            <span>Numbered real corridors below correspond to the same numbered IEEE proxies. Red = proxy out; amber = derated; green = restored.</span>
          </div>}
        </Section>
        <Section title="IEEE-57 restoration playback" note="The geographic evidence selects a damage case; this panel shows its benchmark electrical consequence over time.">
          <NetworkGraph positions={network.positions} snapshot={activeRecovery?.snapshot || simulated?.damage?.snapshot || network.snapshot}
            highlight={highlights} />
          {recoveryStages.length > 0 && <div className="recovery-player">
            <div className="player-head">
              <button onClick={() => setPlaying((value) => !value)}>{playing ? 'Pause' : '▶ Play recovery'}</button>
              <button onClick={() => { setPlaying(false); setRecoveryIndex(0) }}>Reset</button>
              <strong>{activeRecovery.label}</strong><span>{activeRecovery.time.toFixed(2)} h</span>
            </div>
            <input aria-label="Restoration time step" type="range" min="0" max={recoveryStages.length - 1}
              value={recoveryIndex} onChange={(event) => { setPlaying(false); setRecoveryIndex(Number(event.target.value)) }} />
            <div className="player-metrics">
              <span>Load served <strong>{activeRecovery.state?.load_served_pct?.toFixed(1) ?? '—'}%</strong></span>
              <span>Vmin <strong>{activeRecovery.state?.vmin_pu?.toFixed(3) ?? '—'} pu</strong></span>
              <span>Max loading <strong>{activeRecovery.state?.max_line_loading_pct?.toFixed(1) ?? '—'}%</strong></span>
            </div>
          </div>}
        </Section>
      </div>

      <Section title="Generate a balanced proxy ensemble">
        <div className="selection-method">
          <strong>How the candidate is chosen</strong>
          <span><b>1</b> Flood geometry selects real exposed assets.</span>
          <span><b>2</b> The chosen profile supplies damage assumptions—not satellite inference.</span>
          <span><b>3</b> Thirty topology-compatible IEEE pairs cover low, medium and high criticality.</span>
          <span><b>4</b> All are AC-simulated; the run closest to median KPIs is selected automatically.</span>
        </div>
        <div className="controls">
          <label>Damage profile&nbsp;
            <select value={profile} onChange={(event) => changeProfile(event.target.value)}>
              <option value="conservative">Conservative</option>
              <option value="expected">Expected</option>
              <option value="severe">Severe</option>
            </select>
          </label>
          <div className={`profile-preview profile-${profile}`}>
            <strong>{profile[0].toUpperCase() + profile.slice(1)} assumption</strong>
            {PROFILE_ASSUMPTIONS[profile].map((item) => <span key={item.asset}>
              {item.asset}: <b>{item.state}</b>
            </span>)}
          </div>
          <button className="primary" onClick={generate} disabled={busy || !region.simulation_ready}>{busy ? 'Working…' : 'Generate 30 mappings'}</button>
          {batch && <label>Advanced: inspect candidate&nbsp;
            <select value={mappingIndex} onChange={(event) => { setMappingIndex(Number(event.target.value)); setMapFocus('mapping') }}>
              {batch.mappings.map((item, index) => <option key={item.mapping_index} value={index}>
                #{item.mapping_index}{ensemble?.representative_mapping_index === item.mapping_index ? ' · AUTO REPRESENTATIVE' : ''} · {item.criticality_stratum} · L{item.proxy_line_ids.join(' + L')}
              </option>)}
            </select>
          </label>}
          <button onClick={simulate} disabled={!mapping || busy || !region.simulation_ready}>Run selected mapping</button>
        </div>
        <ErrorBox error={error} />
        {mapping && <div className="candidate-selection-status">
          <Badge tone={isRepresentative ? 'good' : 'warn'}>{isRepresentative ? 'AUTO-SELECTED REPRESENTATIVE' : 'MANUAL SENSITIVITY VIEW'}</Badge>
          <span>{isRepresentative
            ? `Candidate #${mapping.mapping_index} is closest to the ensemble median; no manual choice is required.`
            : `Candidate #${mapping.mapping_index} is being inspected manually. Report ensemble percentiles and the auto representative, not this result alone.`}</span>
          {profile !== 'severe' && <span>Damage split is deterministic: the first source/proxy pair receives the stronger state. This is a profile assumption, not a satellite-observed difference between the two lines.</span>}
        </div>}
        {mapping && <div className="mapping-trace">
          <div><Badge tone="info">REAL EVIDENCE</Badge><strong>{mapping.source_asset_ids.map((id) => id.split('.').pop()).join(' + ')}</strong></div>
          <div className="mapping-arrow">→</div>
          <div><Badge tone="warn">RULE</Badge><strong>{mapping.scenario.contingencies[0].damage_rule_id}</strong></div>
          <div className="mapping-arrow">→</div>
          <div><Badge tone="good">IEEE PROXY</Badge><strong>L{mapping.proxy_line_ids.join(' + L')}</strong></div>
        </div>}
        {mapping && <p className="note">
          Pair relation: {mapping.pair_relation} · criticality stratum: {mapping.criticality_stratum} ·
          this selection is one member of a balanced uncertainty ensemble.
        </p>}
        {mapping && <div className="mapping-pairs" aria-label="Real asset to IEEE proxy correspondence">
          {mappingLinks.map((link) => <div className={`mapping-pair state-${link.state}`} key={link.sourceId}>
            <span className="mapping-number">{link.order}</span>
            <div><small>REAL FLOOD-EXPOSED CORRIDOR</small><strong>{link.sourceId.split('.').pop()}</strong></div>
            <span className="mapping-pair-arrow">maps to</span>
            <div><small>IEEE-57 BENCHMARK PROXY</small><strong>L{link.proxyId} · B{link.descriptor?.from_bus ?? '—'}–B{link.descriptor?.to_bus ?? '—'}</strong></div>
            <Badge tone={link.state === 'out' ? 'bad' : link.state === 'restored' ? 'good' : 'warn'}>{link.state}</Badge>
          </div>)}
          <p className="note">The numbered geometry on the left is the real exposed line. L-components on the right are benchmark proxies, not lines located in Kerala. Their simulated outage/restoration status is mirrored back onto the real geometry for interpretation.</p>
        </div>}
      </Section>

      {ensemble && <Section title="Mapping uncertainty — 30 AC-verified runs"
        note={`${ensemble.failed_runs} failed runs · representative mapping #${ensemble.representative_mapping_index}`}>
        <div className="uncertainty-grid">
          <UncertaintyBand label="Initial load served" values={ensemble.percentiles.initial_served_pct} unit="%" />
          <UncertaintyBand label="Energy not served" values={ensemble.percentiles.ens_mwh} unit=" MWh" />
          <UncertaintyBand label="Restoration duration" values={ensemble.percentiles.restoration_duration_h} unit=" h" />
          <UncertaintyBand label="Maximum line loading" values={ensemble.percentiles.maximum_loading_pct} unit="%" />
        </div>
      </Section>}
    </>
  )
}
