# Project Context — Kerala 2026 Flood Satellite Data Pipeline

The goal is to obtain **satellite imagery before and during the 2026 Kerala flood**, together with an **official NRSC flood extent**, for the exact same geographical area.

The data is intended for a downstream flood detection/change detection/ML pipeline.

The project currently uses:

- **NRSC/NDEM** → official flood extent / label
- **Sentinel-1 SAR** → reliable pre-flood and flood-event observations
- **Sentinel-2 L2A** → natural-color optical imagery for visual/contextual information

The same approximately **10 km × 10 km AOI** is used across the satellite datasets.

---

# 1. NRSC/NDEM Flood Data

The Kerala flood layers were discovered from the NRSC/NDEM GeoServer.

GeoServer services:

```text
WMS:
https://ndem.nrsc.gov.in/geoserver_v3_50d/wms

WFS:
https://ndem.nrsc.gov.in/geoserver_v3_50d/wfs
```

The flood event currently being used is:

```text
NRSC Layer:

ndem50d:klflood50dsc09082026_1800hrs

Flood product timestamp:

09 August 2026 - 18 Hr
```

This is the **official flood/inundation extent**, not the original satellite image.

---

# 2. Current Project Structure

```text
~/flood/

├── inspect_flood_layer.py
├── get_flood_coordinate.py
│
├── find_sentinel.py
├── download.py
├── view.py
│
├── find_sentinel2.py
├── download_sentinel2.py
├── view_senti2.py
│
├── kerala_flood_09082026.geojson
│
├── imagery/
│   ├── pre_flood_20260729.tif
│   ├── post_flood_20260810.tif
│   │
│   └── processed/
│       ├── pre_flood_VV.png
│       ├── flood_VV.png
│       ├── pre_flood_VH.png
│       └── flood_VH.png
│
└── optical/
    ├── pre_flood_s2_20260728.tif
    ├── flood_s2_20260810.tif
    │
    └── processed/
        ├── pre_flood.png
        └── flood.png
```

The `.tif` files contain the geospatial/radiometric data.

The processed `.png` files contain only rendered image pixels without:

- titles
- labels
- colorbars
- axes
- borders
- annotations
- comparison layouts

This makes the PNGs suitable for passing into another image-processing pipeline.

---

# 3. `inspect_flood_layer.py`

Downloads and inspects the NRSC Kerala flood layer:

```text
ndem50d:klflood50dsc09082026_1800hrs
```

It found:

```text
Total flood polygons: 544

Flood extent:

West  : 75.71717094
East  : 76.63967381
South : 9.24393922
North : 11.86827229
```

It saves the complete flood geometry as:

```text
kerala_flood_09082026.geojson
```

---

# 4. NRSC Ground Truth

## `kerala_flood_09082026.geojson`

This is the **NRSC flood ground-truth / label data**.

It contains:

```text
544 flood polygons
```

representing areas identified as flooded in the:

```text
09 August 2026 - 18 Hr
```

NRSC product.

This is **vector data**, not satellite imagery.

Conceptually:

```text
GeoJSON polygon
       ↓
"This geographical area was mapped as flooded"
```

Later this can be rasterized into a binary ML mask:

```text
0 = non-flood
1 = flood
```

---

# 5. Selected Flood Coordinate

## `get_flood_coordinate.py`

Reads:

```text
kerala_flood_09082026.geojson
```

and selects a coordinate guaranteed to lie inside one of the NRSC flood polygons.

Selected coordinate:

```text
LAT = 9.764188285
LON = 76.447798435
```

NRSC polygon:

```text
id       = 373
gridcode = 1
```

This coordinate became the center point of the satellite imagery AOI.

---

# 6. Common AOI

Both Sentinel-1 and Sentinel-2 data use approximately the same:

```text
10 km × 10 km
```

AOI.

Bounding box:

```text
West  : 76.40222266993045
South : 9.719272726250448
East  : 76.49337420006954
North : 9.80910384374955
```

Center:

```text
9.764188285, 76.447798435
```

Using the same AOI is important because the pre-flood and flood-event observations need to correspond spatially.

---

# 7. Sentinel-1 SAR Data

Sentinel-1 is the primary satellite source for the actual flood analysis.

It uses **Synthetic Aperture Radar (SAR)** rather than visible light.

A major advantage is that radar observations are not blocked by cloud cover in the same way as optical Sentinel-2 imagery.

This is particularly important for the Kerala monsoon/flood period.

---

# 8. `find_sentinel.py`

Searches the Copernicus Data Space catalogue for Sentinel-1 GRD acquisitions covering:

```text
LAT = 9.764188285
LON = 76.447798435
```

It identified the following useful pair.

## Pre-flood

```text
29 July 2026
00:40 UTC

S1D_IW_GRDH_1SDV_20260729...
```

## Flood / event observation

```text
10 August 2026
00:40 UTC

S1D_IW_GRDH_1SDV_20260810...
```

Timeline:

```text
29 Jul 2026
Sentinel-1 PRE
      │
      │
      ▼
09 Aug 2026 18:00
NRSC Flood Product
      │
      │ ~6h 40m
      ▼
10 Aug 2026 00:40
Sentinel-1 FLOOD/EVENT
```

The 10 August Sentinel-1 acquisition therefore occurred approximately **6 hours 40 minutes after the NRSC flood-product timestamp**.

---

# 9. `download.py`

Downloads Sentinel-1 data through the Copernicus Sentinel Hub Process API.

It produces:

```text
imagery/pre_flood_20260729.tif

imagery/post_flood_20260810.tif
```

Both are georeferenced Sentinel-1 SAR GeoTIFFs.

Processing configuration includes:

```text
Satellite       : Sentinel-1
Product         : GRD
Acquisition mode: IW
Polarization    : DV
Orthorectified  : Yes
Backscatter     : GAMMA0_TERRAIN
```

---

# 10. Sentinel-1 TIFF Bands

Both Sentinel-1 GeoTIFFs contain:

```text
Band 1 → VV
Band 2 → VH
Band 3 → dataMask
```

VV and VH are two different radar polarizations.

They are NOT RGB color channels.

---

# 11. What VV and VH Mean

## VV

```text
Transmit: Vertical
       ↓
     Ground
       ↓
Receive: Vertical

V → V = VV
```

VV is a **co-polarized radar measurement**.

Smooth open water frequently produces low radar backscatter because much of the radar energy is reflected away from the sensor.

Therefore flooded/open-water regions can appear darker than surrounding terrain.

---

## VH

```text
Transmit: Vertical
       ↓
     Ground
       ↓
Receive: Horizontal

V → H = VH
```

VH is a **cross-polarized radar measurement**.

It responds differently to complex scattering, including vegetation and structured surfaces.

---

# 12. Why There Are Four Sentinel-1 Images

There are only **two dates**.

Each date contains two radar polarization measurements:

```text
                 Sentinel-1

                  ┌── VV
29 July PRE ──────┤
                  └── VH


                  ┌── VV
10 August FLOOD ──┤
                  └── VH
```

Therefore the rendered images are:

```text
pre_flood_VV.png
pre_flood_VH.png

flood_VV.png
flood_VH.png
```

---

# 13. Sentinel-1 Polarization Choice

Ideally both VV and VH should be preserved because they contain complementary radar information.

For example, a multi-channel pipeline could use:

```text
PRE:
[VV_pre, VH_pre]

FLOOD:
[VV_flood, VH_flood]
```

or:

```text
[VV_pre,
 VH_pre,
 VV_flood,
 VH_flood]
```

Change features could also be calculated:

```text
ΔVV = VV_flood - VV_pre

ΔVH = VH_flood - VH_pre
```

However, if the downstream pipeline accepts **only one Sentinel-1 polarization**, the current default choice is:

```text
VV
```

Therefore the simplified SAR pipeline becomes:

```text
PRE:
pre_flood_VV

        ↓
     compare
        ↓

FLOOD:
flood_VV
```

This is a practical default for open-water/flood change detection, although VV is not universally superior to VH for every terrain or flood condition.

---

# 14. Sentinel-1 Visualization / Processing

## `view.py`

The original visualization script used Matplotlib and generated images containing:

- title
- white border
- colorbar
- backscatter scale
- labels

Those images were useful for human inspection but were not desirable as input to another image-processing pipeline.

`view.py` was therefore changed to produce **image pixels only**.

Output:

```text
imagery/processed/

├── pre_flood_VV.png
├── flood_VV.png
├── pre_flood_VH.png
└── flood_VH.png
```

No title, colorbar, border, axes, or annotation is included.

The PNG dimensions correspond directly to the raster dimensions.

SAR linear backscatter is converted to dB:

```text
dB = 10 × log10(backscatter)
```

Fixed display ranges are used:

```text
VV:
-25 dB → 0 dB

VH:
-30 dB → -5 dB
```

Importantly, the **same normalization range is used for pre-flood and flood images**.

The pre/post images should NOT be independently percentile-stretched because doing so could distort the apparent radiometric change between acquisitions.

---

# 15. Sentinel-2 Optical Data

Sentinel-2 was additionally investigated because we wanted conventional **natural-color satellite imagery**.

Unlike Sentinel-1 radar imagery, Sentinel-2 is an optical multispectral satellite.

Natural-color imagery is constructed using:

```text
B04 → Red
B03 → Green
B02 → Blue
```

These are combined into:

```text
B04 + B03 + B02
        ↓
       RGB
        ↓
Natural-color satellite image
```

Therefore Sentinel-2 has only one final RGB visualization per date even though the original satellite product contains multiple spectral bands.

---

# 16. `find_sentinel2.py`

Sentinel-2 L2A imagery was searched between:

```text
15 July 2026
        ↓
20 August 2026
```

for the selected flood coordinate.

The following products were found:

```text
16 Jul 2026 → 100.00% cloud
21 Jul 2026 → 92.98% cloud
26 Jul 2026 → 64.69% cloud
28 Jul 2026 → 56.79% cloud
31 Jul 2026 → 76.77% cloud

05 Aug 2026 → 97.15% cloud
10 Aug 2026 → 83.62% cloud
15 Aug 2026 → 99.44% cloud
17 Aug 2026 → 38.71% cloud
20 Aug 2026 → 62.46% cloud
```

The selected acquisitions were:

## Pre-flood optical

```text
Date:
28 July 2026

Cloud metadata:
56.79%

Product:
S2A_MSIL2A_20260728T051241_N0512_R019_T43PFL_20260728T101710
```

## Flood-period optical

```text
Date:
10 August 2026

Cloud metadata:
83.62%

Product:
S2B_MSIL2A_20260810T050649_N0512_R019_T43PFL_20260810T085431
```

---

# 17. `download_sentinel2.py`

Downloads Sentinel-2 L2A imagery using the same Copernicus authentication and Sentinel Hub Process API.

Files:

```text
optical/pre_flood_s2_20260728.tif

optical/flood_s2_20260810.tif
```

The TIFF contains:

```text
Band 1 → B04 / Red
Band 2 → B03 / Green
Band 3 → B02 / Blue
Band 4 → SCL
Band 5 → dataMask
```

RGB bands are requested as reflectance.

SCL and dataMask use DN values.

---

# 18. Sentinel-2 Cloud Limitation

The Sentinel-2 flood-period image was successfully downloaded.

However, visual inspection showed that the flood-period image is **heavily covered by clouds**.

This is consistent with the catalogue cloud metadata:

```text
10 August 2026
83.62% cloud
```

Therefore:

```text
Sentinel-2 flood image
        ↓
Clouds obscure ground
        ↓
Flood surface cannot be reliably observed
```

Image processing or RGB stretching cannot recover ground information that is physically hidden by clouds.

For this reason, Sentinel-2 is NOT currently considered the primary source for flood-event detection.

Instead:

```text
Sentinel-1 SAR
      ↓
Primary flood observation

Sentinel-2 RGB
      ↓
Optical/contextual imagery
```

A clearer Sentinel-2 acquisition exists on:

```text
17 August 2026
Cloud metadata: 38.71%
```

but this occurs approximately one week after the NRSC flood product.

Therefore it should not be presented as equivalent to the 09/10 August flood-event observation.

---

# 19. `view_senti2.py`

The Sentinel-2 viewing script was changed to generate only the natural-color image pixels.

It creates:

```text
optical/processed/

├── pre_flood.png
└── flood.png
```

No:

```text
title
cloud label
white border
axis
annotation
comparison layout
```

is included.

RGB is generated from:

```text
B04 → Red
B03 → Green
B02 → Blue
```

and converted to an 8-bit RGB PNG for downstream image processing.

The original GeoTIFF should still be preserved because it contains the original reflectance/geospatial information.

---

# 20. PNG vs GeoTIFF

There are now two representations of the satellite data.

## GeoTIFF

Example:

```text
imagery/pre_flood_20260729.tif
```

Contains:

```text
actual raster values
georeferencing
CRS
multiple bands
higher radiometric information
```

This is preferable for geospatial analysis and ML when the downstream pipeline supports GeoTIFF/numerical raster input.

---

## PNG

Example:

```text
imagery/processed/pre_flood_VV.png
```

Contains:

```text
8-bit rendered image pixels
```

These are useful when another pipeline specifically expects ordinary image files.

The PNGs intentionally contain no visualization decorations.

---

# 21. Current Dataset Relationship

```text
                    Kerala 2026 Flood
                           │
                           │
                           ▼
                  NRSC/NDEM Flood Map
                  09 Aug 2026 18:00
                           │
                           ▼
             kerala_flood_09082026.geojson
                           │
                     544 polygons
                           │
                           ▼
                  Selected flood point
            9.764188285, 76.447798435
                           │
                           ▼
                  ~10 km × 10 km AOI
                           │
            ┌──────────────┴──────────────┐
            │                             │
            ▼                             ▼
       SENTINEL-1                    SENTINEL-2
           SAR                          OPTICAL
            │                             │
        VV + VH                     B04+B03+B02
            │                             │
       ┌────┴────┐                  ┌─────┴─────┐
       │         │                  │           │
      PRE      FLOOD               PRE        FLOOD
    29 Jul     10 Aug             28 Jul      10 Aug
       │         │                  │           │
       │         │                  │        CLOUDY
       │         │                  │           │
       └────┬────┘                  └─────┬─────┘
            │                             │
            ▼                             ▼
       PRIMARY DATA                  CONTEXTUAL
      FOR FLOOD CHANGE                 DATA
            │
            │
            ▼
       NRSC flood label
```

---

# 22. Recommended Primary Flood Inputs

For actual flood/change detection, the primary data should currently be:

```text
Sentinel-1 PRE
29 July 2026

+

Sentinel-1 FLOOD
10 August 2026

+

NRSC Flood Label
09 August 2026 18:00
```

If both SAR polarizations are supported:

```text
INPUT PRE:
VV_pre + VH_pre

INPUT FLOOD:
VV_flood + VH_flood

LABEL:
NRSC flood extent
```

If only **one SAR image/channel per timestamp** is supported:

```text
INPUT 1:
imagery/processed/pre_flood_VV.png

INPUT 2:
imagery/processed/flood_VV.png

LABEL:
kerala_flood_09082026.geojson
```

with:

```text
VV = selected single Sentinel-1 polarization
```

---

# 23. Most Important Raw Data Files

```text
kerala_flood_09082026.geojson
        ↓
NRSC official flood extent / label


imagery/pre_flood_20260729.tif
        ↓
Sentinel-1 SAR BEFORE flood


imagery/post_flood_20260810.tif
        ↓
Sentinel-1 SAR FLOOD / immediately after mapped event


optical/pre_flood_s2_20260728.tif
        ↓
Sentinel-2 optical PRE-flood


optical/flood_s2_20260810.tif
        ↓
Sentinel-2 optical flood-period image
BUT heavily cloud-obscured
```

---

# 24. Simplified Current ML Pipeline

For a single-polarization SAR pipeline:

```text
           PRE-FLOOD VV
           29 Jul 2026
                │
                │
                ▼
        pre_flood_VV.png
                │
                │
                ├──────────────┐
                │              │
                │              ▼
                │       CHANGE DETECTION
                │              ▲
                │              │
                ├──────────────┘
                │
                ▼
          FLOOD VV
          10 Aug 2026
                │
                ▼
          flood_VV.png


                 +
                 │
                 ▼

      NRSC Flood Ground Truth
       09 Aug 2026 18:00
                 │
                 ▼
kerala_flood_09082026.geojson
```

---

# 25. Important Current Limitation

The NRSC label is still vector GeoJSON covering a much larger Kerala flood extent.

The satellite sample is a smaller approximately:

```text
10 km × 10 km
```

raster AOI.

Therefore the label still needs to be:

1. clipped to the exact satellite AOI,
2. rasterized,
3. aligned to the satellite raster dimensions/geotransform.

The desired result is something such as:

```text
flood_mask.tif
```

where:

```text
0 = non-flood
1 = flood
```

with exactly the same:

```text
width
height
bounds
CRS
pixel grid
```

as the Sentinel-1 raster.

This will give the final aligned dataset:

```text
PRE SAR
   +
FLOOD SAR
   +
NRSC binary flood mask
   ↓
pixel-aligned ML sample
```

---

# 26. Flood–Electrical Infrastructure H3 Mapping

The segmented flood output in:

```text
process-satellite/flood_VH_mask.png
```

is now georeferenced with the exact affine transform from:

```text
imagery/post_flood_20260810.tif
```

The actual positive mask pixels are used as the flood geometry. The rectangular
bounding boxes in `flood_VH_regions.csv` are not treated as flooded areas; that CSV is
used for the 38 region IDs, areas, centroids, and mean change scores.

The new stage is located at:

```text
power_mapping/
├── download_power_data.py
├── map_flood_power_h3.py
├── README.md
├── data/       # downloaded release archives/extracted GeoJSONL; gitignored
└── output/     # generated joins and QA artifacts; gitignored
```

It downloads all GeoJSONL releases from:

```text
https://github.com/ramSeraph/indian_power_infra/releases
```

for transformers, substations, power sources, power lines, towers, and pylons. The
release page identifies REC/Bharatmaps, GatiShakti/Ministry of Power, Survey of
India/NCOG, and VEDAS as upstream sources.

## Spatial method

```text
flood mask pixel (row, col)
        ↓ GeoTIFF affine transform
longitude, latitude (EPSG:4326)
        ↓
Uber H3 cell (default resolution 12)
        ↓
same-cell and nearby electrical-asset join
```

Distances are calculated in metres using UTM zone 43N (`EPSG:32643`). Exact electrical
asset/flood intersections are evaluated against the 1024 × 1024 binary mask. A 5 km
buffer around the satellite AOI is retained so nearest infrastructure just outside the
image is visible. `nearby_*` fields default to a 100 m radius.

## Current run

```text
Flood pixels:                    54,006
Flood regions:                  38
H3 resolution:                  12
Occupied flood H3 cells:        17,887
Infrastructure search buffer:   5 km
Candidate assets retained:      14
  transformers:                 12
  power lines:                  2
Exact flood-overlapping assets: 0
Closest transformer to mask:    1,023.89 m
Closest power line to mask:     3,975.76 m
```

No substation, mapped power-source, tower, or pylon feature from these releases was
found in the AOI plus 5 km buffer. This is a statement about the coverage of the
selected public releases, not proof that no such real-world infrastructure exists.

## Generated outputs

```text
power_mapping/output/
├── flood_pixels_power_h3.csv
├── h3_flood_power_summary.csv
├── flood_regions_power_summary.csv
├── electrical_assets_aoi_buffer.geojson
├── electrical_assets_flood_exposure.csv
├── flood_power_overlay.png
└── summary.json
```

`flood_pixels_power_h3.csv` is the pixel-level result. Every positive segmented pixel
has its raster row/column, longitude/latitude, flood region, mean change score, H3 cell,
same-H3 electrical counts/IDs, nearby electrical counts, and nearest mapped asset by
class.

Run the stage with:

```bash
cd /home/sai-nivedh-26/fyp/final-year-simulation
source /home/sai-nivedh-26/fyp/proj/bin/activate
python power_mapping/download_power_data.py
python power_mapping/map_flood_power_h3.py
```

This was the first H3/electrical join. Its sparse infrastructure coverage motivated a
Kerala-wide search for a stronger showcase AOI.

---

# 27. Flood and Electrical Infrastructure Showcase AOI

A Kerala-wide spatial intersection was run between all 544 NRSC flood polygons and
the downloaded electrical-infrastructure releases. Nine transmission-line features
were found to intersect the official flood geometry. The richest presentation area
was selected near Eloor/Ernakulam.

```text
Center latitude:  10.068
Center longitude: 76.323
AOI:              approximately 15 km × 15 km
Bounding box:
  West:  76.25457295168385
  South: 10.000626661875673
  East:  76.39142704831613
  North: 10.135373338124326
```

This AOI contains:

```text
Power-line segments:               31
Transformers:                       3
Named 66 kV substations:            2
Power sources:                      1 (Eloor CCGT)
Power-line/flood intersections:     2
Rasterized NRSC flood pixels:   2,734
```

The two line/flood intersections are actual geometry intersections between the VEDAS
transmission-line release and the official NRSC flood polygons. Other mapped assets
are shown in their geographic positions and are not automatically claimed as flooded.

## Satellite observations

```text
Sentinel-1 SAR before:       29 Jul 2026
Sentinel-1 SAR flood event:  10 Aug 2026 00:40 UTC
Sentinel-2 RGB before:       24 Jul 2026
Sentinel-2 RGB flood event:  10 Aug 2026
```

The Sentinel-1 event acquisition remains approximately 6 hours 40 minutes after the
NRSC timestamp. The Sentinel-2 flood-day tile has 65.73% cloud metadata and is used as
true-colour context, not as the primary flood observation.

## Showcase implementation and outputs

```text
power_mapping/
├── build_flood_power_showcase.py
└── showcase/
    ├── data/
    │   ├── sentinel1_pre_20260729.tif
    │   ├── sentinel1_flood_20260810.tif
    │   ├── sentinel2_pre_20260724.tif
    │   └── sentinel2_flood_20260810.tif
    └── output/
        ├── final_flood_power_map.png
        ├── s1_pre_overlay.png
        ├── s1_flood_overlay.png
        ├── s2_pre_overlay.png
        ├── s2_flood_overlay.png
        ├── electrical_assets_showcase.geojson
        ├── nrsc_flood_showcase.geojson
        └── showcase_metadata.json
```

`final_flood_power_map.png` is the presentation-ready 2 × 2 comparison. Every panel
uses the identical extent and overlays the same infrastructure and NRSC boundaries.

The four scoped GeoTIFF downloads plus outputs occupy approximately 51 MB. After the
showcase was verified, the reproducible national power-release cache was deleted,
freeing approximately 1.1 GB. It can be restored with:

```bash
python power_mapping/download_power_data.py
```

## H3 impact-grid extension

The presentation AOI now also has a resolution-8 H3 analysis grid generated by:

```bash
python power_mapping/add_h3_showcase.py
```

Current H3 result:

```text
AOI cells:                       352
Cells intersecting NRSC flood:     8
Flood cells containing lines:      3
Flood cells containing transformers: 0
Nearest transformer distance:   3,930.27 m
```

The three transformer records occupy two H3 cells. Two records share cell
`886031a5a5fffff` and are 4,933.29 m from the flood geometry; the nearest transformer
is in cell `886031accbfffff`, 3,930.27 m away. These are marked as nearby monitoring
candidates, not directly flooded transformers.

Machine-readable outputs:

```text
power_mapping/showcase/output/h3_impact_cells.geojson
power_mapping/showcase/output/h3_asset_impact.csv
power_mapping/showcase/output/h3_impact_summary.json
```

The presentation-ready H3 image is:

```text
power_mapping/showcase/output/final_flood_power_h3_map.png
```
