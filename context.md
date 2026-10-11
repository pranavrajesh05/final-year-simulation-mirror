# Project handoff context

Last updated: 2026-10-11 (Asia/Kolkata)

Latest update on 2026-10-11: the existing Copernicus OAuth configuration from
`/home/sai-nivedh-26/fyp/final-year-simulation/.env` was copied without exposing
its values to this worktree's ignored `.env` (mode 600). Bihar Sentinel ingestion
completed successfully. The UI now remounts GeoJSON when event/time changes, fits
Leaflet to the selected observation's actual geometry, shows a pulsing impact-area
marker, and offers a date-scrubbable Sentinel-1/Sentinel-2 map overlay.

This file is the resumption point for another agent. Read it before changing the
project. The current work is intentionally uncommitted because it is an active
integration worktree containing the user's changes.

## 1. Project objective

The final-year project is an AI-guided post-disaster power-grid restoration
decision-support prototype. The intended pipeline is:

```text
NRSC/NDEM flood observations + Sentinel imagery
                    ↓
timestamped flood footprint / exposure evidence
                    ↓
public electrical-asset geometry overlay
                    ↓
explicit damage assumptions
                    ↓
uncertainty-aware transfer to IEEE-57 benchmark proxies
                    ↓
AC-verified restoration simulation and playback
```

The system must never claim that an IEEE-57 branch is a physical Kerala/KSEB
component. It is a benchmark scenario transfer. Geographic exposure is real
evidence; component failure and IEEE mapping are assumptions with provenance.

## 2. Repository and worktree layout

Primary integration worktree (continue here):

```text
/home/sai-nivedh-26/Documents/ChatGPT/final-year-project/geo-grid-integration
branch: integration/geo-grid
base commit: c060fe6 (added simulation for review 2)
```

Other existing worktrees/reference checkouts:

```text
/home/sai-nivedh-26/fyp/v2
branch: v2/review2-sim
purpose: original Review-2 simulation implementation

/home/sai-nivedh-26/fyp/final-year-simulation
branch: satellite
purpose: earlier satellite/GIS work
```

Do not implement new integration work in the reference checkouts unless the user
explicitly requests it. Preserve all unrelated changes. Do not reset or clean the
integration worktree: most integration work is currently uncommitted.

## 3. Python and frontend environments

Requested Python environment:

```text
/home/sai-nivedh-26/Downloads/final-year/final/bin/python
```

It contains the simulation dependencies plus Shapely. A separate older GIS
environment also exists at `/home/sai-nivedh-26/fyp/proj`, but prefer `final` for
new reproducible commands unless an older script needs the GIS environment.

Frontend:

```text
grid-restoration-ui/node_modules
```

Leaflet 1.9.4 and React-Leaflet 5.0.0 were added. `node_modules` is approximately
111 MB. Do not introduce a large web mapping framework unless necessary.

## 4. Storage constraint

The user has only about 11 GB free on the filesystem (96% used). The integration
worktree is currently about 145 MB. Follow these rules:

- Do not download full national or global rasters by default.
- Limit Sentinel acquisitions and request AOI-sized processed imagery.
- Prefer compact PNG visual products and GeoJSON subsets.
- Do not retain large raw Sentinel scenes unless explicitly requested.
- Process large archives one at a time and delete reproducible temporary data.
- Check `df -h .` and `du -sh <target>` before any potentially large download.
- Never rerun the approximately 1.1 GB national electrical-data download merely
  to inspect existing output.

## 5. What has been implemented

### 5.1 GIS → IEEE-57 integration

Core backend files:

```text
powerSystem_sim/backend/integration/criticality.py
powerSystem_sim/backend/integration/mapper.py
powerSystem_sim/backend/integration/pipeline.py
powerSystem_sim/backend/api/routes.py
powerSystem_sim/scripts/run_integration.py
powerSystem_sim/tests/test_integration.py
```

The mapping method:

1. Exact flood/asset geometry identifies exposed source assets.
2. Exposure does not directly mean failure.
3. Conservative/expected/severe profiles translate exposure into explicit damage
   assumptions.
4. IEEE-57 line pairs are grouped by electrical criticality strata (low, medium,
   high), using loading, edge betweenness, incident load, N-1 effect and topology.
5. A fixed seed (`7`) generates a balanced ensemble of 30 proxy mappings.
6. Every mapping is run through the existing restoration simulator and AC power
   flow. P10/P50/P90 results describe mapping uncertainty.

Provenance travels with each contingency:

```text
source_event_id
source_asset_ids
exposure_evidence
damage_rule_id
mapping_batch_id
mapping_method
mapping_seed
proxy_criticality_stratum
assumption_ids
```

The pre-existing API omission for `repairable` was also fixed in the contingency
request model.

### 5.2 Existing Eloor/Kochi event

Real event identifier:

```text
KERALA_ELOOR_2026_08_09
```

Evidence:

- 37 mapped public assets in the AOI.
- Two VEDAS transmission-line geometries (`...15030` and `...15033`) exactly
  intersect the NRSC flood polygon.
- They are treated as one parallel exposed corridor.
- No individually located power transformer/substation was found directly inside
  the flood footprint.
- Bharatmaps transformer rows were identified as town-level aggregates and are
  excluded from direct component mapping.
- Transformer impacts remain an explicit hypothetical what-if scenario in
  `powerSystem_sim/scenarios/GEO_TRANSFORMER_WHATIF.json`.

Do not claim that the two real lines are IEEE L5/L18. L5/L18 is one representative
benchmark proxy pair, not a geographical identity.

### 5.3 Ensemble results already computed

Stored under:

```text
power_mapping/integration_data/batches/
```

All 90 mappings completed (30 per damage profile), with zero failed runs.

Expected-profile representative mapping:

```text
representative mapping: #4
proxy: L5 + L18
initial load served: P10 93.892%, P50 100%, P90 100%
energy not served: P10 0, P50 0, P90 221.829 MWh
restoration duration: P50 11.25 h, P90 12.525 h
maximum loading: P50 74.74%, P90 84.763%
```

These are uncertainty results across proxy placements, not physical Kerala grid
forecasts.

### 5.4 Interactive UI

Main UI implementation:

```text
grid-restoration-ui/src/views/IntegrationView.jsx
grid-restoration-ui/src/index.css
grid-restoration-ui/src/api.js
grid-restoration-ui/src/NetworkGraph.jsx
grid-restoration-ui/src/App.jsx
```

The old static SVG map was replaced with Leaflet. Current functionality:

- wheel/pinch zoom and pan;
- street and dark tile basemaps;
- layer controls for NRSC flood polygons, electrical assets and Eloor SAR/H3;
- clickable asset tooltips/popups;
- region/view selector;
- event selector populated by the backend;
- NRSC observation-time slider for ingested event timelines;
- IEEE-57 network displayed beside geographic evidence;
- AC-restoration playback with play/reset/time scrubber;
- live load served, Vmin and maximum loading metrics;
- simulation buttons disabled for evidence-only regions.

The misleading thick white selected-line stroke was removed. Selected transmission
corridors retain orange geometry with a dashed cyan selection halo.

The Vite proxy target was corrected to `http://127.0.0.1:8001`.

### 5.5 Automatic NRSC/NDEM + Sentinel ingestion

Main runner:

```text
power_mapping/event_pipeline.py
```

It supports:

```bash
python power_mapping/event_pipeline.py discover
python power_mapping/event_pipeline.py ingest-ndem --ndem-event-id <EVENT_ID>
```

`discover` reads the official public NDEM feed:

```text
https://ndem.nrsc.gov.in/documents/ndemV5/API/dbFetch.php?module=getActiveFloods
```

For each layer, the runner constructs the public NDEM GeoServer WFS request,
downloads real polygons, groups timestamps by event ID, derives the combined bbox,
and writes an event manifest. It then uses the official Copernicus Data Space
Catalog and Process APIs to find and render matching Sentinel-1 and Sentinel-2
acquisitions when credentials are configured.

Storage policy:

- maximum 6 dates per Sentinel collection by default;
- 768 × 768 processed PNGs;
- no large raw Sentinel scene retention;
- cached files are reused;
- per-response safety limit is 350 MB.

The runner can also ingest explicit historical official files/URLs:

```bash
python power_mapping/event_pipeline.py ingest \
  --event-id <id> --name <name> --region <region> \
  --bbox WEST SOUTH EAST NORTH --start YYYY-MM-DD --end YYYY-MM-DD \
  --nrsc-snapshot ISO_TIMESTAMP=/path/or/wfs/url
```

Repeat `--nrsc-snapshot` to create a multi-observation timeline.

### 5.6 Real ingested events

Events live under:

```text
power_mapping/integration_data/events/
```

Current event manifests:

1. `kerala_nrsc_aug_2026`
   - one supplied official NRSC observation;
   - 544 polygons;
   - 1.3 MB total;
   - evidence-only catalog event (the separate Eloor event is simulation-ready).

2. `ndem_fl_br_2026_01`
   - automatically discovered and downloaded from live public NDEM WFS;
   - Bihar Flood 2026;
   - three official observations:
     - 2026-10-07 10:30 UTC: 749 polygons;
     - 2026-10-07 18:00 UTC: 535 polygons;
     - 2026-10-08 18:00 UTC: 1,456 polygons;
   - approximately 16 MB total after Sentinel ingestion;
   - six Sentinel-1 SAR dates: 2026-09-26, 09-28, 09-29, 10-03, 10-06, 10-08;
   - six Sentinel-2 dates: 2026-09-25, 09-27, 09-30, 10-01, 10-05, 10-08;
   - appears in the UI event selector with a three-step NRSC time slider;
   - evidence-only until electrical asset geometry for Bihar is ingested.

This demonstrates that the app is no longer hard-coded to Eloor.

## 6. Credentials and external access

Sentinel downloads require a Copernicus Data Space Sentinel Hub OAuth client.
Template:

```text
.env.example
```

Create an untracked `.env` at the worktree root containing:

```env
CDSE_CLIENT_ID=...
CDSE_CLIENT_SECRET=...
```

No credentials are currently stored in the repository. Never print, commit or copy
the secret into `context.md`, logs or frontend code.

After credentials are supplied, rerun without `--no-sentinel`:

```bash
/home/sai-nivedh-26/Downloads/final-year/final/bin/python \
  power_mapping/event_pipeline.py ingest-ndem \
  --ndem-event-id NDEM_FL_BR_2026_01
```

The official endpoints used are:

```text
OAuth token:
https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token

Catalog:
https://sh.dataspace.copernicus.eu/catalog/v1/search

Process API:
https://sh.dataspace.copernicus.eu/api/v1/process
```

## 7. API endpoints

Integration endpoints in `powerSystem_sim/backend/api/routes.py`:

```text
GET  /integration/events
GET  /integration/events/{event_id}
GET  /integration/events/{event_id}/image
GET  /integration/events/{event_id}/timeline/{index}/image
POST /integration/map
GET  /integration/ensembles/{batch_id}
POST /scenarios/custom
```

`/integration/events` discovers `events/*/manifest.json` dynamically. A newly
ingested event therefore appears after the backend restarts; React code does not
need a new hard-coded event entry.

## 8. Run commands

Backend:

```bash
cd /home/sai-nivedh-26/Documents/ChatGPT/final-year-project/geo-grid-integration
MPLCONFIGDIR=/tmp/mpl-cache \
PYTHONPATH=powerSystem_sim \
/home/sai-nivedh-26/Downloads/final-year/final/bin/python \
  -m uvicorn backend.api.routes:app \
  --app-dir powerSystem_sim \
  --host 127.0.0.1 \
  --port 8001
```

Frontend:

```bash
cd /home/sai-nivedh-26/Documents/ChatGPT/final-year-project/geo-grid-integration/grid-restoration-ui
npm run dev -- --host 127.0.0.1
```

Open:

```text
http://127.0.0.1:5173/
```

The last session left local frontend/backend servers running, but a future agent
must not assume those processes survived. If the UI reports 502, check that the API
is running on port 8001 and that `vite.config.js` targets `127.0.0.1:8001`.

## 9. Verification already completed

Latest successful checks:

```text
npm run build
  passed (69 modules)

npm run lint
  no new IntegrationView errors; only older repository warnings

pytest powerSystem_sim/tests/test_integration.py -q
  4 passed

git diff --check
  passed
```

Full simulation suite was previously run after the core integration changes:

```text
20 passed
```

Live browser checks completed:

- Leaflet map rendered with no console errors.
- Zoom control worked.
- Region switching worked.
- Non-Eloor regions disabled simulation controls.
- Representative Eloor mapping ran successfully.
- Restoration playback displayed actual simulation snapshots.
- Bihar event appeared in the event selector.
- Bihar event exposed a range slider with maximum index `2` (three observations).
- Region camera behavior was corrected on 2026-10-11: `FitRegion` now uses the
  selected region bbox instead of allowing the full flood layer to override every
  viewport. Live check: northern extent showed a 50 km scale and Eloor showed 5 km.
- Generating a mapping now auto-fits the two real exposed Eloor corridors (about a
  1 km map scale) and gives each a permanent numbered label such as
  `1. REAL 15030 → IEEE L5`.
- The real-to-proxy link is now explicit in paired cards with real asset ID, IEEE
  line ID and endpoint buses. Changing the representative candidate refreshes both
  cards and Leaflet labels; a stale Leaflet-layer-key bug found during live testing
  was fixed.
- Running restoration mirrors IEEE proxy state onto the corresponding real map
  geometry: line 15030/L5 was verified red/out at damage state and green/restored
  after `Close line L5 (B6-B7)`; line 15033/L18 remained amber/derated.
- A `Focus mapped assets` control returns the map to the mapped real corridors after
  the user explores another viewport.
- Profile ambiguity was fixed on 2026-10-11. Changing conservative/expected/severe
  now clears the prior batch and simulation, shows the assumption before generation,
  and colors the source geometry from the planned contingency. Expected was live-
  verified as corridor 1 out + corridor 2 derated 30%; severe as both corridors out.
- The map now has a visible exposure inventory. For Eloor the exact result is two
  transmission-line overlaps, zero substations and zero transformers. It also states
  that the nearest contextual substation is 462 m away and the nearest transformer
  record is about 3.9 km away, preventing context records from being mistaken for
  flood-damaged equipment.
- Candidate-selection interpretation was clarified on 2026-10-11. The UI now
  explains that flood geometry selects the real assets, the damage profile supplies
  assumptions, 30 topology-compatible IEEE pairs span low/medium/high criticality,
  and the representative is automatically selected as the successful run closest
  to ensemble-median KPIs. The candidate dropdown is labelled as an advanced
  sensitivity inspector; manually selected candidates are explicitly not the main
  reported result.
- For Expected, the current deterministic rule assigns the first source/proxy pair
  `out` and the second `derated 30%`. The UI explicitly warns that this ordering is
  a scenario assumption, not a satellite-observed difference between real lines
  15030 and 15033. Do not claim otherwise. A balanced mirrored-assignment ensemble
  is a defensible future sensitivity enhancement but was not adopted without a
  complete new 30-run validation summary.

## 10. Known limitations and honesty constraints

1. Only Eloor currently has both exact local asset geometry and a validated exposed
   two-line corridor. Other regions are evidence-only.
2. The Bihar event has real multi-time flood geometry but no Bihar electrical-asset
   overlay yet. Do not enable its IEEE simulation until asset ingestion and exposure
   rules are implemented.
3. Bihar Sentinel imagery has been downloaded. Other events may still need the
   ingestion command rerun to populate their Sentinel timeline.
4. A timestamped NRSC polygon is an observed inundation footprint. A restoration
   hour in IEEE-57 is simulated time. Do not conflate them.
5. NRSC polygon intersection proves exposure, not line/transformer failure.
6. Public electrical datasets are incomplete and are not a KSEB operational model.
7. The application header still mentions “Kerala 2018 flood use case” from the
   Review-2 project. This is stale relative to the 2026 NDEM event work and should
   be made event-neutral next.
8. The dynamic event summary currently reports zero grid assets for evidence-only
   events. This is intentional until regional asset ingestion exists, but the top
   summary copy could be made clearer.
9. The React map now displays dynamic Sentinel frames as a georeferenced layer and
   exposes sensor/date controls. Verify visual registration for each new large AOI;
   Process API imagery uses the manifest bbox.

## 11. Recommended next work, in order

1. Generalize electrical-asset extraction by AOI without restoring the entire 1.1
   GB national cache permanently. Stream or download one source archive at a time,
   extract the event bbox, then delete the archive.
2. Produce `exposure_bundle.geojson` per event instead of using a single global
   Eloor exposure bundle.
3. Refactor `generate_mapping_batch` to accept `event_id` and load that event's
   exposure bundle. Keep simulation disabled when no eligible corridor/assets exist.
4. Add backend tests for dynamic event manifests, timeline ordering and path safety.
5. Make the UI header event-neutral and add a clear source/provenance drawer.
6. Only after several regions are asset-backed, compare restoration consequences
   across events. Do not compare evidence-only flood area directly with IEEE impact.
7. If the Expected out/derated assignment becomes a reported research result rather
   than a demonstration assumption, build and fully AC-validate a mirrored assignment
   ensemble so both possible source-line assignments are represented.

## 12. Important files to read first

For fastest resumption, inspect in this order:

```text
context.md
INTEGRATION.md
power_mapping/README.md
power_mapping/event_pipeline.py
powerSystem_sim/backend/integration/mapper.py
powerSystem_sim/backend/integration/criticality.py
powerSystem_sim/backend/api/routes.py
grid-restoration-ui/src/views/IntegrationView.jsx
grid-restoration-ui/src/NetworkGraph.jsx
powerSystem_sim/tests/test_integration.py
```

## 13. Current Git state

Target branch requested by the user:

```text
integration
```

The integration implementation is intended to be committed and pushed to this
branch. Secrets remain in the ignored `.env`; only `.env.example` may be committed.
