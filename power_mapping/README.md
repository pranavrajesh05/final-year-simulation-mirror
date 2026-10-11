# Flood–Electrical Infrastructure H3 Mapping

## Automated NRSC + Sentinel event ingestion

`event_pipeline.py` creates event folders that the backend and map discover at
runtime. It keeps the official NRSC observation timeline separate from Sentinel
context imagery and from simulated restoration time.

Discover recent public NDEM flood notices:

```bash
python power_mapping/event_pipeline.py discover
```

Download every public NDEM polygon timestamp for one discovered event and the
matching Sentinel timeline:

```bash
python power_mapping/event_pipeline.py ingest-ndem \
  --ndem-event-id NDEM_FL_BR_2026_01
```

Add `--no-sentinel` when validating NRSC ingestion before configuring CDSE.

Ingest one event. Repeat `--nrsc-snapshot` for every official observation in the
event timeline:

```bash
python power_mapping/event_pipeline.py ingest \
  --event-id kerala_aug_2026 \
  --name "Kerala flood — August 2026" \
  --region "Kerala" \
  --bbox 75.71 9.24 76.64 11.87 \
  --start 2026-08-01 --end 2026-08-15 \
  --nrsc-snapshot 2026-08-09T18:00:00+05:30=kerala_flood_09082026.geojson
```

For multiple NRSC observations:

```bash
  --nrsc-snapshot 2026-08-09T18:00:00+05:30=/path/flood_09.geojson \
  --nrsc-snapshot 2026-08-10T18:00:00+05:30=/path/flood_10.geojson \
  --nrsc-snapshot 2026-08-12T18:00:00+05:30=/path/flood_12.geojson
```

Copy `.env.example` to `.env` and provide a Copernicus Data Space OAuth client.
The job searches the official catalog, selects at most six dates per collection,
and downloads compact Sentinel-1/2 PNG products. It does not retain large raw
scenes. Use `--no-sentinel` to validate NRSC input before credentials are ready.

NDEM's public site exposes event notices, but some vector products require an
authorized portal session. Consequently, the runner accepts official GeoJSON/WFS
exports as local paths or URLs; it never screen-scrapes a private download route.

This stage georeferences every positive pixel in `process-satellite/flood_VH_mask.png`
with the affine transform from `imagery/post_flood_20260810.tif`, assigns an Uber H3
cell, and joins it to public Indian electrical-infrastructure releases.

The mask—not each region's rectangular CSV bounding box—is used as the flood geometry.
`flood_VH_regions.csv` supplies region IDs, areas, and mean change scores.

## Setup and run

```bash
cd /home/sai-nivedh-26/fyp/final-year-simulation
source /home/sai-nivedh-26/fyp/proj/bin/activate

python power_mapping/download_power_data.py
python power_mapping/map_flood_power_h3.py
```

Defaults:

- H3 resolution 12 (about three segmented pixels per occupied flood cell in this AOI)
- 5 km infrastructure search buffer around the 10 km × 10 km raster
- 100 m threshold for `nearby_*` columns
- UTM zone 43N (`EPSG:32643`) for metre-based distances

Example override:

```bash
python power_mapping/map_flood_power_h3.py \
  --h3-resolution 13 \
  --search-buffer-km 10 \
  --nearby-metres 250
```

## Outputs

- `flood_pixels_power_h3.csv`: one row per segmented flood pixel, with row/column,
  coordinate, region, H3 cell, same-cell assets, nearby counts, and nearest asset.
- `h3_flood_power_summary.csv`: one row per H3 flood cell.
- `flood_regions_power_summary.csv`: the original 38 region rows enriched with
  geospatial centroids and counts of pixels near each asset class.
- `electrical_assets_aoi_buffer.geojson`: clipped candidate assets with source
  properties and H3 cells.
- `electrical_assets_flood_exposure.csv`: exact raster overlap and nearest flooded
  pixel distance for every candidate asset.
- `flood_power_overlay.png`: quick visual QA overlay.
- `summary.json`: parameters, counts, and per-source scan statistics.

Source releases: <https://github.com/ramSeraph/indian_power_infra/releases>.
The release page identifies REC/Bharatmaps, Ministry of Power/GatiShakti, Survey of
India/NCOG, and VEDAS as upstream sources. Preserve the attribution and licensing
metadata from those releases when redistributing outputs.

## Presentation showcase AOI

The first 10 km AOI had sparse infrastructure coverage in these public releases. A
Kerala-wide intersection search therefore selected a second AOI where mapped power
lines actually cross the official NRSC flood geometry and several component classes
fit in one satellite tile.

```text
Center: 10.068 N, 76.323 E
Area:   approximately 15 km × 15 km near Eloor/Ernakulam
```

Run:

```bash
python power_mapping/download_power_data.py
python power_mapping/build_flood_power_showcase.py
```

The current national power-data cache was removed after the successful build to save
about 1.1 GB. Run `download_power_data.py` again only when rebuilding or selecting a
new AOI.

The showcase contains:

- Sentinel-1 VV before/flood imagery from 29 July and 10 August 2026.
- Sentinel-2 true-colour before/flood imagery from 24 July and 10 August 2026.
- Official NRSC flood polygons from 09 August 2026 18:00.
- 31 mapped power-line segments, three transformer records, two named 66 kV
  substations, and the Eloor CCGT power plant.
- Two mapped power-line geometries intersecting the official flood polygons.

The presentation image is:

```text
power_mapping/showcase/output/final_flood_power_map.png
```

Sentinel-2 flood imagery is visibly cloud affected. The Sentinel-1 SAR panel is the
primary event observation; the optical panel provides true-colour context.

## H3 impact grid

After the showcase has been built, add the analytical grid with:

```bash
python power_mapping/add_h3_showcase.py
```

The grid uses H3 resolution 8. Cells are classified independently from the visual
asset markers:

- cyan: intersects an NRSC flood polygon;
- orange: intersects flood and contains a mapped power-line geometry;
- red outline: contains one or more transformer records;
- purple outline: contains one or more substations;
- green outline: contains a mapped power source.

Current result:

```text
AOI H3 cells:                  352
Flood-intersecting cells:        8
Flood + power-line cells:        3
Flood + transformer cells:       0
Nearest transformer to flood: 3.93 km
```

The absence of a direct transformer/flood cell is kept explicit. Transformer cells are
still highlighted as nearby monitoring candidates rather than being falsely marked as
flooded.

Outputs:

```text
power_mapping/showcase/output/
├── final_flood_power_h3_map.png
├── s1_flood_h3_overlay.png
├── s2_flood_h3_overlay.png
├── h3_impact_cells.geojson
├── h3_asset_impact.csv
└── h3_impact_summary.json
```
