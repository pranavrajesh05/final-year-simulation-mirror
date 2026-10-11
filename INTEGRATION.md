# Geographic exposure → IEEE-57 integration

This module translates real Kerala flood exposure into reproducible **benchmark
proxy scenarios**. It does not claim that an IEEE-57 branch is a physical KSEB
branch.

## Current evidence

- Event: `KERALA_ELOOR_2026_08_09`.
- Exact exposed assets: VEDAS/OSM line records `15030` and `15033`.
- The two geometries form one parallel corridor.
- Direct, accurately located power transformers: none in the current AOI.
- Bharatmaps transformer rows are town-level aggregates and are excluded from
  individual equipment failure mapping.
- The completed statewide sequential scan found zero directly intersecting,
  individually located transformer/substation candidates in the selected public
  releases. `GEO_TRANSFORMER_WHATIF` is therefore explicitly hypothetical.

## Commands

Use the existing GIS environment to rebuild the compact exposure bundle:

```bash
/home/sai-nivedh-26/fyp/proj/bin/python power_mapping/export_exposure_bundle.py
```

Generate and run an ensemble with the existing simulation environment:

```bash
MPLCONFIGDIR=/tmp/mpl-cache PYTHONPATH=powerSystem_sim \
  /home/sai-nivedh-26/Downloads/final-year/final/bin/python \
  powerSystem_sim/scripts/run_integration.py \
  --profile expected --ensemble-size 30 --seed 7
```

Run the storage-safe statewide transformer/substation evidence search:

```bash
/home/sai-nivedh-26/fyp/proj/bin/python \
  power_mapping/find_flooded_transformer_evidence.py --list-only
```

Remove `--list-only` only after reviewing reported archive sizes. The search
holds one archive at a time, keeps only direct flood intersections, deletes its
own temporary extraction, and stops below 8 GB free space.

## UI/API

The React dashboard adds **Geo → grid integration** before the existing damage
and restoration tabs. It presents the flood evidence and IEEE proxy network side
by side and keeps the mapping trace visible.

New endpoints:

- `GET /integration/events`
- `GET /integration/events/{event_id}`
- `GET /integration/events/{event_id}/image`
- `POST /integration/map`
- `GET /integration/ensembles/{batch_id}`

The existing `POST /scenarios/custom` executes a selected proxy mapping through
the normal cascade, emergency control, restoration, and AC-verification chain.

## Storage policy

- Abort batch/search work below 8 GB free.
- Keep full restoration snapshots only for the representative ensemble member.
- Never retain nationwide raw infrastructure archives.
- Do not download PFDelta or duplicate the existing satellite GeoTIFFs for this
  integration.
