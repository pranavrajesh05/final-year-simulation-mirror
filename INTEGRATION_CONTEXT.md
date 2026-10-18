# Post-Disaster Grid Restoration — Integration Context

**Branch:** `integration`  
**Last updated:** 2026-10-19  
**Scope:** Kerala-only KSEB real-topology integration, flood evidence pipeline, AC power flow simulation, decision-support dashboard.

---

## 1. What This System Does

This is a **post-disaster decision support tool for KSEB field engineers and operations control centres**. When a flood or cyclone hits Kerala, it:

1. Ingests satellite flood-inundation evidence (NRSC/NDEM polygons, Sentinel SAR/optical imagery)
2. Cross-references the flood zone against the real KSEB power grid topology (substations, feeders from `pse.kseb.in`)
3. Identifies which 400/220/110/66/33 kV feeders and substations are flood-exposed
4. Detects **parallel double-circuit corridors** (the critical failure pattern — both circuits of the same route go under water simultaneously)
5. Runs an ensemble of AC power-flow simulations using IEEE-57 as a computational proxy
6. Generates a prioritised restoration action list for field crews
7. Visualises everything in a Next.js dashboard with live playback of the restoration sequence

---

## 2. Repository Layout

```
geo-grid-integration/
├── powerSystem_sim/                   # FastAPI backend (port 8001)
│   └── backend/
│       ├── api/routes.py              # All REST endpoints
│       ├── integration/
│       │   ├── mapper.py              # KSEB→IEEE-57 mapping, ensemble batch generation
│       │   └── pipeline.py           # run_ensemble() — runs all N AC simulations
│       ├── restoration/               # Restoration planner (hybrid_ml, ac_only, priority_pjm)
│       ├── simulation/                # IEEE-57 AC power flow (pandapower)
│       └── networks/pglib.py          # IEEE-57 benchmark network loader
│
├── power_mapping/
│   ├── kseb_topology/                 # Real KSEB GeoJSON files (pse.kseb.in v3.2)
│   │   ├── substations.geojson        # 620 substations
│   │   ├── feeders_400kv.geojson      # 20 400 kV feeders
│   │   ├── feeders_220kv.geojson      # 99 220 kV feeders
│   │   ├── feeders_110kv.geojson      # 434 110 kV feeders
│   │   ├── feeders_66kv.geojson       # 131 66 kV feeders
│   │   └── feeders_33kv.geojson       # 242 33 kV feeders
│   └── integration_data/
│       ├── events/                    # Per-event directories (one per flood event)
│       │   ├── kerala_nrsc_aug_2026/  # Kerala NRSC August 2026 (simulation-ready)
│       │   │   ├── manifest.json
│       │   │   └── exposure_bundle.geojson   # KSEB assets extracted for this event
│       │   └── KERALA_ELOOR_2026_08_09/      # Eloor/Kochi event (evidence-only)
│       │       ├── manifest.json
│       │       └── exposure_bundle.geojson
│       └── exposure_bundle.geojson    # Legacy global bundle (not used for Kerala events)
│
└── grid-restoration-ui-next/          # Next.js 16 frontend (port 3000)
    └── src/
        ├── app/
        │   ├── page.tsx               # Events listing page
        │   └── events/[id]/
        │       ├── page.tsx
        │       └── EventDashboard.tsx # Main dashboard component
        ├── components/
        │   ├── EventMap.tsx           # Leaflet map with flood + exposure layers
        │   ├── RestorationChart.tsx   # Load % + Vmin + loading charts
        │   ├── RestorationNetworkDiagram.tsx  # Schematic corridor status diagram
        │   ├── EnsembleChart.tsx      # Ensemble percentile scatter
        │   ├── PipelineFlow.tsx       # 8-step pipeline progress indicator
        │   └── ui.tsx                 # Badge, Section, Loading, ErrorMsg, etc.
        └── lib/api.ts                 # All backend API calls + TypeScript types
```

---

## 3. Real KSEB Topology Source

**Source:** `pse.kseb.in` — KSEB's public GIS portal (qgis2web / OpenLayers), version 3.2 as of 31/03/2026.

The GeoJSON files were scraped from the portal's WFS/tile endpoints. They contain:

| Layer | Count | Fields |
|---|---|---|
| substations.geojson | 620 | name, Location, voltage_kv |
| feeders_400kv.geojson | 20 | name, feeder_code (e.g. 4MDKZ_I), length_km |
| feeders_220kv.geojson | 99 | same |
| feeders_110kv.geojson | 434 | same |
| feeders_66kv.geojson | 131 | same |
| feeders_33kv.geojson | 242 | same |
| generating_stations.geojson | 132 | name, capacity_mw |

**Naming convention for parallel circuits:**  
`"Feeder Name I"` and `"Feeder Name II"` (Roman numeral suffix) — this is the corridor detection key.  
**Feeder codes:** `4MDKZ_I` = 400 kV Madakkathara-Kozhikode Circuit I. Prefix digit = voltage class (4=400kV, 2=220kV, 1=110kV, 6=66kV, 3=33kV).

**Kerala bounding box used for filtering:** `(74.8°E, 8.2°N, 77.4°E, 12.8°N)`

---

## 4. Flood Evidence Sources

### 4a. NRSC / NDEM Satellite Flood Maps
- **Provider:** National Remote Sensing Centre (NRSC), India — NDEM (National Disaster & Emergency Management) portal
- **Format:** GeoJSON polygons of water-inundated areas derived from Sentinel-1 SAR composite
- **Used for:** Direct spatial intersection with KSEB assets to flag flood-exposed components

### 4b. Sentinel Imagery
- **Sentinel-1 GRD (SAR):** C-band radar, cloud-penetrating, primary flood detection
- **Sentinel-2 L2A (optical):** RGB true-colour confirmation where cloud-free
- Both accessed via the backend's timeline API and shown as raster overlay in the Leaflet map

### 4c. Event Manifests
Each event has a `manifest.json` in `integration_data/events/<event_id>/` with:
```json
{
  "event_id": "kerala_nrsc_aug_2026",
  "name": "Kerala NRSC flood — August 2026",
  "region": "Kerala (Wayanad / Kozhikode corridor)",
  "bbox": [75.35, 11.25, 76.20, 11.90],
  "start": "2026-08-05", "end": "2026-08-09",
  "simulation_ready": true,
  "nrsc_snapshots": [...]
}
```
`simulation_ready: true` means a parallel corridor was detected in the flood zone.

---

## 5. Events Currently Loaded (Kerala-only)

The backend filters all events to Kerala bbox `(74.8, 8.2, 77.4, 12.8)`. Non-Kerala events (Tamil Nadu, Andhra Pradesh, Assam, etc.) are excluded from the API response.

| Event ID | Name | Status | Corridors Detected |
|---|---|---|---|
| `kerala_nrsc_aug_2026` | Kerala NRSC flood — August 2026 | Simulation Ready | 5 corridors (see §6) |
| `KERALA_ELOOR_2026_08_09` | Kerala NRSC Eloor — August 2026 | Evidence Only | 0 (no parallel circuit in flood zone) |

---

## 6. KSEB Corridor Detection — What It Is and Why It Matters

**Definition:** A corridor = two parallel transmission circuits of the same route that both pass through the flood zone. If one is damaged, the other is too — simultaneous outage.

**Why critical:** A 400 kV double circuit carries ~1200–1400 MW. Loss of both circuits simultaneously can cascade to load shedding across multiple districts.

**Detection algorithm** (in `extract_kseb_assets()` / exposure bundle builder):
1. For each KSEB feeder in the event's bbox, check spatial intersection with NRSC flood polygons
2. Group feeders by name pattern: strip trailing `" I"` / `" II"` / `" No.I"` / `" No.II"` — feeders with the same base name form a corridor group
3. If a group has ≥ 2 flood-intersecting circuits → mark as `scenario_eligible: true`, assign `corridor_group_id`

**Corridors detected in `kerala_nrsc_aug_2026`:**

| Group ID | Feeders | Voltage | Feeder Codes | Length |
|---|---|---|---|---|
| `kerala_nrsc_aug_2026_KSEB_CORRIDOR_1` | Madakkathara-Kozhikode I + II | 400 kV | 4MDKZ_I, 4MDKZ_II | ~90 km each |
| `kerala_nrsc_aug_2026_KSEB_CORRIDOR_2` | Mysore-Kozhikkode No.I + No.II | 400 kV | 4MYKO_I, 4MYKO_II | ~96 km each |
| `kerala_nrsc_aug_2026_KSEB_CORRIDOR_3` | Punnapra-Edathua I + II | 110 kV | 1PUEH_I, 1PUEH_II | ~16 km each |
| `kerala_nrsc_aug_2026_KSEB_CORRIDOR_4` | Thiruvalla-Mavelikkara I + II | 66 kV | 6TVMV_I, 6TVMV_II | ~20 km each |
| `kerala_nrsc_aug_2026_KSEB_CORRIDOR_5` | Thirunelveli-Kottayam GIS No.I + No.II | 400 kV | 4TNKO_I, 4TNKO_II | ~126 km each |

The exposure bundle for this event has `flood_exposed: true` on all 10 corridor feeders and their nearby substations.

**Property differences between KSEB and OSM assets:**
- KSEB bundles: `flood_exposed: true`, `source: "kseb_pse_v3.2"`, `corridor_group_id`
- OSM bundles (legacy): `exact_flood_intersection: true`
- All UI code checks both properties.

---

## 7. End-to-End Pipeline — Step by Step

```
Flood Event
    │
    ▼
[Step 1] Satellite Observation
    NRSC publishes flood GeoJSON polygons (water extents per snapshot timestamp)
    Sentinel-1 SAR captures radar backscatter change over flooded area
    Backend stores: integration_data/events/<id>/nrsc_flood.geojson
    API: GET /integration/events → lists all Kerala events with metadata
         GET /integration/events/<id> → returns flood + exposure + timeline + manifest
    │
    ▼
[Step 2] KSEB Asset Extraction
    POST /integration/events/<id>/extract-kseb-assets
    → Reads all KSEB GeoJSON files from power_mapping/kseb_topology/
    → Spatially intersects feeders and substations with flood bbox + NRSC polygons
    → Detects parallel corridor pairs (Roman numeral suffix grouping)
    → Writes exposure_bundle.geojson to integration_data/events/<id>/
       Each feature has: asset_id, asset_role, name, voltage_kv, feeder_code,
                         length_km, flood_exposed, corridor_group_id, scenario_eligible
    → Updates manifest.json: sets simulation_ready: true if ≥1 corridor found
    │
    ▼
[Step 3] Flood Intersection Review
    Dashboard shows:
    - Geographic map (Leaflet) with NRSC flood polygons (blue) and exposed KSEB assets (coloured by voltage)
    - Corridor detection panel listing each parallel pair with voltage, feeder code, length
    - Flood-exposed asset inventory (count of exact overlaps by type)
    - Sentinel imagery overlay (SAR/optical toggle with timeline scrubber)
    │
    ▼
[Step 4–6] Damage Scenario Mapping
    UI: User picks damage profile (Conservative / Expected / Severe) and which corridor to simulate
    POST /integration/map  {profile, event_id, ensemble_size=10, seed=7, corridor_id}
    → generate_mapping_batch() in mapper.py:
       a. Loads exposure_bundle.geojson
       b. Selects the specified corridor (or highest-voltage default)
       c. Gets real KSEB feeder IDs (source_asset_ids), e.g. ["4MDKZ_I_feat_42", "4MDKZ_II_feat_43"]
       d. For each of N=10 ensemble members:
          - Picks a proxy line PAIR from IEEE-57 criticality strata (low/medium/high)
          - Assigns damage rule: PARALLEL_CORRIDOR_SEVERE_V1 / _EXPECTED / _CONSERVATIVE
          - Creates a Scenario object: {id, contingencies: [{component_type:line, id:L_proxy, status:out|derated}]}
          - For "expected" profile: first 5 = Variant A (circuit1=out, circuit2=derated), next 5 = Variant B (mirrored)
       e. Returns MappingBatch JSON:
          {batch_id, event_id, profile, ensemble_size, seed, corridor_id,
           kseb_source_feeders: [{asset_id, name, voltage_kv, feeder_code, length_km}],
           kseb_exposed_corridor: {asset_id: "feeder name (400 kV)"},
           mappings: [{mapping_index, criticality_stratum, source_asset_ids, proxy_line_ids,
                       proxy_descriptors: [{id, name, from_bus, to_bus, rating_mva, baseline_loading_pct}],
                       assignment_variant, scenario}]}
    │
    ▼
[Step 7] Ensemble Simulation
    POST /integration/ensembles/run  {profile, event_id, ensemble_size=10, seed=7, corridor_id}
    → run_ensemble() in pipeline.py:
       a. Calls generate_mapping_batch() to get (or reuse) the batch
       b. Saves batch to batches/<batch_id>.json
       c. For each of 10 mappings:
          - Calls run_scenario(mapping.scenario, policies=["hybrid_ml"], with_snapshots=False)
          - IEEE-57 AC power flow: pandapower, Newton-Raphson, tolerance 1e-6 pu
          - Records: converged, initial_served_pct, final_served_pct, ens_mwh,
                     restoration_duration_h, minimum_voltage_pu, maximum_loading_pct
       d. Computes ensemble percentiles (P10/P50/P90) across all runs
       e. Identifies representative mapping (median final_served_pct)
       f. Saves summary to batches/<batch_id>_summary.json
       g. Returns EnsembleSummary JSON
    │
    ▼
[Step 8] Detailed Simulation (optional, per-candidate)
    UI: User selects a specific mapping candidate and clicks "Run Simulation"
    POST /scenarios/custom  {scenario}
    → run_scenario() with with_snapshots=True, all policies
    → Returns SimulationResult:
       {scenario, damage: {snapshot, damaged_state},
        plans: {
          hybrid_ml:   {initial_state, final_state, curve, steps, stop_reason, outstanding},
          ac_only:     {...},
          priority_pjm:{...}
        }}
    Each step in plan.steps:
       {step, t_start_h, t_end_h, action: {id, label, kind, element_type, element_id, duration_h},
        snapshot: {buses:[{id,vm_pu,va_deg,in_service}], lines:[{id,in_service,loading_percent}], trafos:[...]},
        state: {load_served_pct, vmin_pu, vmax_pu, max_line_loading_pct, total_load_mw, converged},
        delta: {served_mw, energized_buses}, rationale, rank}
    │
    ▼
[Dashboard Output] Decision Support Display
    See §8 for what the UI shows at each stage
```

---

## 8. Dashboard UI — What Each Section Shows

### 8a. Events Listing Page (`/`)
- **Header:** "Post-Disaster Grid Restoration · KSEB Kerala grid topology · NRSC/NDEM satellite evidence"
- **Counters:** Total events / Simulation Ready / Evidence Only (all Kerala-only)
- **8-step pipeline:** Animated progress indicator
- **Event cards:** Name, region, simulation-ready badge, date range

### 8b. Event Dashboard (`/events/<id>`)

**Header bar (sticky):**
- Event name + Simulation Ready / Evidence Only badge
- Profile badge (conservative/expected/severe)
- P50 restoration duration (hours) — from ensemble percentiles
- Initial served % — P50 from ensemble
- Profile switcher buttons

**Geographic Evidence Map (Leaflet, left panel):**
- Base tiles: OpenStreetMap
- Blue polygons: NRSC flood inundation
- Coloured lines: KSEB feeders by voltage (400kV=red, 220kV=amber, 110kV=green, 66kV=blue, 33kV=purple)
- Bold blue lines (weight 4): corridor feeders highlighted
- Substation markers with popups showing real name, voltage, feeder code, length
- Sentinel imagery overlay: SAR (Sentinel-1) or optical (Sentinel-2) with date scrubber
- Observation timeline scrubber for multi-snapshot events
- Clicking a feeder → popup + zoom

**KSEB Kerala Grid panel (right panel):**
- Detected corridors section: shows each parallel pair with feeder names, voltage, codes, lengths — highlighted in amber
- Flood-exposed asset inventory: grid of clickable cards (click = zoom map to that line)
- Voltage legend
- "Extract KSEB Assets" button if not yet extracted

**Processing Pipeline progress bar:**  
8 steps: Satellite Obs → Asset Extract → Intersection → Damage Profile → Criticality Strata → Pair Generator → Ensemble Run → Result

**Damage Profile + Ensemble Generator section:**
- 3 profile buttons with description:
  - Conservative: single corridor out, others unchanged
  - Expected: mirrored ensemble (Variant A: circuit1=out, circuit2=derated; Variant B: reversed)
  - Severe: all corridors out simultaneously
- **Corridor selector:** buttons for each of the 5 detected corridors, coloured by voltage. Default = highest voltage (400 kV). Selecting a different corridor re-runs the full pipeline for that specific failure.
- **Generate Ensemble** button → calls `/integration/map` then `/integration/ensembles/run`
- Corridor mapping cards: show `KSEB Feeder name → AC Model Line (proxy)` with MVA, loading %, damage rule, assignment variant, and live status badge (OUT / DERATED / RESTORED)
- **Inspect Candidate cards:** grid of all 10 mapping candidates, each showing real KSEB feeder name, voltage, proxy line IDs, criticality stratum colour dot, "REP" badge on representative. Clicking zooms the geographic map to that feeder's location.

**Ensemble Chart section (after ensemble runs):**
- Scatter/box chart of all 10 runs: restoration duration vs initial served %
- P10/P50/P90 bands
- Representative mapping highlighted

**Restoration Playback section (after "Run Simulation"):**
- Left: Geographic map showing corridor lines highlighted with real-time status colour
- Right: **Schematic network diagram** — clean node-link SVG showing only the 2 corridor lines:
  - Horizontal rows per line (not geographic projection)
  - Bus endpoint circles coloured by voltage
  - Line segment coloured by status: green=active, red-dashed=out, amber=high load
  - Live label: `Thirunelveli-Kottayam GIS No.II · 400 kV · 4TNKO_II · 126 km · proxy L42 (629 MVA) [OUT]`
  - Step counter: "Step 1 / 2"
- Play / Pause / Reset + timeline scrubber
- State metrics: Load Served %, Vmin (pu), Max Loading %

**Charts section:**
- **Load Served (%):** time series from damage state → each restoration step. If flat at 100% (IEEE-57 proxy doesn't shed load), shows explanatory note.
- **Voltage profile & Thermal loading:** Vmin (pu, purple, left axis) + Max line loading % (red dashed, right axis) per restoration step — these always change when proxy lines are tripped.

**Field Crew Priority List:**
- Ordered by step sequence (as determined by hybrid_ml restoration planner)
- Each card shows:
  - Step number (coloured circle)
  - Action label (e.g. "Close line L5 (B6-B7)") + kind badge (CLOSE LINE / REPAIR / RECONNECT LOAD)
  - Complete-by time (hours from event), work duration
  - Voltage improvement: `Vmin +X.X mpu` (change in milliperunit)
  - Thermal loading change: `Loading -X.X%`
  - Post-step voltage: `→ Vmin 0.946 pu`
  - Rationale text (from restoration planner, e.g. "improves voltage profile. Verified: AC converged; Vmin 0.9471 pu, max loading 71.22%")
- Outstanding / unrepairable components shown in red warning block

---

## 9. IEEE-57 Proxy — What It Is and Why

**The fundamental limitation:** Real KSEB topology has ~620 substations and thousands of bus bars — running a full AC power flow on the real network would require licensed KSEB SCADA/EMS data (state estimation, real-time MW loading, protection settings). That data is not publicly available.

**The proxy approach:**  
IEEE-57 bus system is a standard benchmark from the IEEE power systems test case archive. It has 57 buses, 80 lines, 7 generators. It is used as the computational engine for:
1. Simulating what happens when 2 critical lines trip (the proxy for the KSEB corridor outage)
2. Running the restoration planner to find optimal switching/repair sequence
3. Verifying voltage and thermal limits after each restoration step

**What the mapping does:**  
`source_asset_id` (real KSEB feeder) → `proxy_line_id` (IEEE-57 line number, e.g. L42)  
The mapping preserves criticality level: a high-criticality KSEB feeder maps to a high-criticality IEEE-57 line pair (one with similar baseline loading %, similar network position in terms of betweenness centrality).

**What is real vs proxy:**

| Real (KSEB) | Proxy (IEEE-57) |
|---|---|
| Feeder names, feeder codes | Line IDs (L5, L42, etc.) |
| Voltage kV (400/220/110/66/33) | Per-unit voltage (1.0 base) |
| Length km, rating MVA | IEEE-57 thermal rating |
| Geographic coordinates | No geographic meaning |
| Flood exposure (spatial) | Contingency assignment |
| Restoration label ("Close Madakkathara-Kozhikode I") | IEEE-57 switching operation |

**Important:** The `voltage_kv: 1.0` in proxy line descriptors is IEEE-57 per-unit base voltage — NOT 1 kV. The UI explicitly does not display proxy line voltages.

---

## 10. Backend API Endpoints (routes.py)

| Method | Path | Description |
|---|---|---|
| GET | `/integration/events` | List all Kerala events (manifest + summary for each) |
| GET | `/integration/events/<id>` | Full event detail: flood GeoJSON, exposure bundle, timeline, manifest |
| POST | `/integration/events/<id>/extract-kseb-assets` | Run KSEB spatial extraction for this event |
| POST | `/integration/map` | Generate scenario mapping batch `{profile, event_id, ensemble_size, seed, corridor_id}` |
| POST | `/integration/ensembles/run` | Run full ensemble + save summary `{profile, event_id, ensemble_size, seed, policy, corridor_id}` |
| GET | `/integration/ensembles/<batch_id>` | Retrieve saved ensemble summary |
| POST | `/scenarios/custom` | Run detailed simulation with snapshots for one scenario |
| GET | `/network` | IEEE-57 network info (bus positions, base snapshot) |
| GET | `/integration/events/<id>/timeline/<idx>/image` | Sentinel satellite image for a specific timeline index |

**CORS:** All origins allowed (development). Backend runs on port 8001.

---

## 11. Frontend State Machine (EventDashboard.tsx)

State variables and their role:

```
profile          → "conservative" | "expected" | "severe"
selectedCorridorId → which KSEB corridor to simulate (null = highest-voltage default)
batch            → MappingBatch from /integration/map
mappingIdx       → which of the 10 ensemble members is being inspected
ensemble         → EnsembleSummary from /integration/ensembles/run
simResult        → SimulationResult from /scenarios/custom (detailed run)
recoveryIdx      → current step index in restoration playback
playing          → auto-advance playback
zoomAssetId      → triggers map zoom to a specific KSEB feeder
```

**Generate flow:**
```
handleGenerate()
  → generateMappings(profile, eventId, 10, 7, corridorId) → sets batch
  → runEnsemble(profile, eventId, 10, 7, corridorId)      → sets ensemble
  → auto-selects representative mapping index
```

**Simulate flow:**
```
handleSimulate()
  → runCustomScenario(mapping.scenario) → sets simResult
  → recoveryStages = [damage snapshot, ...step snapshots]
  → playback scrubber drives recoveryIdx → drives network diagram + chart
```

---

## 12. Key Design Decisions and Tradeoffs

### Why KSEB PSE data and not OSM?
OSM's Kerala power infrastructure is incomplete — it has major 400 kV lines but misses most 66/33 kV distribution, many substations, and critically does not have the parallel circuit naming that enables corridor detection. KSEB's own GIS portal (`pse.kseb.in`) has the real topology including all feeder codes and circuit numbering.

### Why IEEE-57 as proxy instead of a synthetic Kerala network?
Building a synthetic Kerala AC network would require load data, generation dispatch, and transmission impedances — none of which are publicly available. IEEE-57 is an established power systems benchmark with well-characterised behaviour. The proxy mapping preserves relative criticality (high-loading lines map to high-criticality proxy lines) while the real KSEB corridor identity (feeder name, code, geography) is preserved in the UI layer.

### Why ensemble of 10 instead of 30?
30 scenarios × ~20-30s each ≈ 10+ minutes. 10 scenarios ≈ 60 seconds, acceptable for a UI that shows progress. The ensemble size is configurable (1–120) but the default is 10 for the UI.

### Why schematic network diagram instead of geographic?
400 kV Kerala feeders span 90–130 km. On a 480×340 SVG canvas, a geographic projection draws a 3 px line across the full canvas and labels overlap at every scale. A schematic (horizontal rows per line, bus nodes at left/right) shows the same status information clearly regardless of physical distance.

### What "simulation_ready" means vs "evidence only"
- **Simulation Ready:** At least one parallel double-circuit corridor exists where both circuits intersect the flood polygon. This satisfies the corridor-pair requirement for the IEEE-57 proxy mapping.
- **Evidence Only:** Flood data is available, KSEB assets are extracted, but no parallel circuit pair was both flood-exposed simultaneously. The flood may only expose single circuits, isolated substations, or distribution feeders without a matching partner.

---

## 13. Security Notes

- CDSE (Copernicus Data Space Environment) credentials (`CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET`) are in `.env` (mode 600, git-ignored). Never committed, never printed, never passed to frontend.
- Python venv for this project: `/home/sai-nivedh-26/Downloads/final-year/final`
- All API calls are localhost-only during development. CORS is open only because both frontend (3000) and backend (8001) run on the same machine.

---

## 14. Files Changed in the Integration Phase (this branch)

### Backend
- `powerSystem_sim/backend/api/routes.py`
  - Added `_KERALA_BBOX`, `_is_kerala()` filter
  - Removed hardcoded global first event from `integration_events()`
  - Per-event manifest lookup with `seen_ids` deduplication
  - Added `POST /integration/ensembles/run` with `EnsembleRunIn` model
  - Added `corridor_id` to both `MappingIn` and `EnsembleRunIn`
  - Threaded `corridor_id` to `generate_mapping_batch()` and `run_ensemble()`

- `powerSystem_sim/backend/integration/mapper.py`
  - `generate_mapping_batch()` now accepts `corridor_id: str | None`
  - When `corridor_id` provided: uses that specific corridor group
  - When None: defaults to highest-voltage corridor (previously: first group encountered)
  - `batch_id` now includes corridor slug to keep batches separate per corridor

- `powerSystem_sim/backend/integration/pipeline.py`
  - `run_ensemble()` now accepts and passes through `corridor_id`

- `power_mapping/integration_data/events/KERALA_ELOOR_2026_08_09/manifest.json` (created)

### Frontend
- `grid-restoration-ui-next/src/lib/api.ts`
  - `generateMappings()` and `runEnsemble()` accept `corridorId?: string`
  - `CurvePoint.served_pct` optional, added `energized_buses`, `critical_served_mw`
  - `RestoreStep` updated with `delta`, `rationale`, `rank`, full `action` fields
  - `Plan` updated with `outstanding`, `total_load_mw` in `final_state`
  - Added `extractKsebAssets()` export

- `grid-restoration-ui-next/src/app/page.tsx`
  - Updated subtitle to "KSEB Kerala grid topology"
  - Updated footer to "KSEB Kerala grid topology (pse.kseb.in v3.2)"

- `grid-restoration-ui-next/src/app/events/[id]/EventDashboard.tsx` (major rewrite)
  - Removed IEEE-57 network section, removed `NetworkFlow` import
  - Added `detectedCorridors` computed from exposure bundle
  - Added `selectedCorridorId` state
  - Added corridor selector UI (voltage-coloured buttons)
  - Replaced "Inspect candidate" dropdown with visual cards grid
  - Added `RestorationNetworkDiagram` integration
  - Added Field Crew Priority List with voltage/loading deltas
  - Added `extractKsebAssets()` call for Kerala events
  - Fixed `exposureInventory` to check both `flood_exposed` and `exact_flood_intersection`
  - Replaced IEEE proxy labels with real KSEB feeder metadata
  - Removed all IEEE-57 / IEEE proxy language from UI text

- `grid-restoration-ui-next/src/components/EventMap.tsx`
  - Added `zoomToAssetId` prop
  - Added `featureLayerMap` ref for Leaflet layer lookup
  - Fixed `isDirect` to check both KSEB and OSM flood properties
  - Fixed popup to show real KSEB name, voltage, feeder code, length
  - Corridor lines highlighted blue (weight 4)
  - Map zoom: tries Leaflet layer first, falls back to GeoJSON coordinate bbox

- `grid-restoration-ui-next/src/components/RestorationChart.tsx` (rewritten)
  - Two sub-charts: Load Served % + Voltage/Thermal loading
  - Prepends damage state as t=0 point
  - Flat-100% detection with explanatory note
  - Dual Y-axes: Vmin (left, purple) + max loading % (right, red dashed)

- `grid-restoration-ui-next/src/components/RestorationNetworkDiagram.tsx` (new)
  - Schematic node-link SVG (not geographic projection)
  - Shows only the 2 corridor lines from the active mapping
  - Coloured by live simulation status (active/high/out)
  - Bus endpoint circles, proxy line IDs, rating MVA, status badge

- `grid-restoration-ui-next/src/components/EnsembleChart.tsx` (existing, minor fixes)
- `grid-restoration-ui-next/src/components/PipelineFlow.tsx` (existing)
