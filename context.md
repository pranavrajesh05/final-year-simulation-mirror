## Project Context — Kerala 2026 Flood Satellite Data Pipeline

The goal is to obtain **satellite imagery before and during the 2026 Kerala flood**, together with an **official NRSC flood extent**, for the exact same geographical area. This can later be used for flood detection/change detection or ML training.

### 1. NRSC/NDEM Flood Data

We discovered the Kerala flood layers from the NRSC/NDEM GeoServer.

GeoServer services being used:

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

## Current Files

Your directory currently contains/uses these main files:

```text
~/flood/
│
├── inspect_flood_layer.py
├── get_flood_coordinate.py
├── find_sentinel.py
├── download.py
├── view.py
│
├── kerala_flood_09082026.geojson
│
└── imagery/
    ├── pre_flood_20260729.tif
    └── post_flood_20260810.tif
```

### `inspect_flood_layer.py`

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

### `kerala_flood_09082026.geojson`

This is the **NRSC flood ground-truth/label data**.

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
"This geographical area was flooded"
```

Later this can be rasterized into a binary ML mask:

```text
0 = non-flood
1 = flood
```

---

### `get_flood_coordinate.py`

Reads:

```text
kerala_flood_09082026.geojson
```

and selects a coordinate that is guaranteed to lie inside one of the flood polygons.

The selected coordinate is:

```text
LAT = 9.764188285
LON = 76.447798435
```

NRSC polygon:

```text
id       = 373
gridcode = 1
```

This coordinate became the center point of our satellite imagery AOI.

---

## Sentinel-1 Satellite Data

We chose **Sentinel-1 SAR** because radar imagery is suitable for flood monitoring and isn't blocked by cloud cover in the same way optical imagery is.

### `find_sentinel.py`

Searches the Copernicus Data Space catalogue for Sentinel-1 GRD acquisitions covering:

```text
LAT = 9.764188285
LON = 76.447798435
```

It identified this useful pair:

```text
PRE-FLOOD

29 July 2026
00:40 UTC

S1D_IW_GRDH_1SDV_20260729...
```

and:

```text
DURING/POST-FLOOD

10 August 2026
00:40 UTC

S1D_IW_GRDH_1SDV_20260810...
```

The NRSC flood product sits between them:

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
Sentinel-1 POST
```

---

## `download.py`

This is the script that actually downloads the **satellite imagery** using the Copernicus Sentinel Hub Process API.

AOI:

```text
Center:

LAT = 9.764188285
LON = 76.447798435
```

Approximately a:

```text
10 km × 10 km
```

area.

Actual bounding box:

```text
West  : 76.40222266993045
South : 9.719272726250448
East  : 76.49337420006954
North : 9.80910384374955
```

It downloads:

```text
imagery/pre_flood_20260729.tif
```

and:

```text
imagery/post_flood_20260810.tif
```

Both are georeferenced Sentinel-1 SAR GeoTIFFs.

---

## `imagery/pre_flood_20260729.tif`

This is the **satellite image before the flood**.

```text
Satellite : Sentinel-1
Date      : 29 July 2026
Type      : SAR
Product   : GRD
Mode      : IW
```

Contains:

```text
Band 1 → VV
Band 2 → VH
Band 3 → dataMask
```

This represents the condition of the area **before the NRSC flood event**.

---

## `imagery/post_flood_20260810.tif`

This is the **satellite image during/immediately after the mapped flood event**.

```text
Satellite : Sentinel-1
Date      : 10 August 2026
Type      : SAR
Product   : GRD
Mode      : IW
```

Contains:

```text
Band 1 → VV
Band 2 → VH
Band 3 → dataMask
```

The acquisition occurred roughly **6 hours 40 minutes after the timestamp of the NRSC 09-Aug flood product**.

---

## `view.py`

Used only for **visualizing the SAR GeoTIFFs**.

It reads the VV/VH radar values, converts the backscatter to dB for visualization, and creates PNG images such as:

```text
pre_flood_VV.png
post_flood_VV.png

pre_flood_VH.png
post_flood_VH.png
```

These PNGs are for human viewing.

The `.tif` files should remain the actual data used for processing/ML.

---

# Overall Data Relationship

The complete sample we have created is therefore:

```text
                    Kerala 2026 Flood

                NRSC/NDEM Flood Mapping
                09 Aug 2026 - 18 Hr
                         │
                         ▼
          kerala_flood_09082026.geojson
                         │
                    544 polygons
                         │
                         ▼
                flooded coordinate
                         
             9.764188285, 76.447798435
                         │
          ┌──────────────┴──────────────┐
          │                             │
          ▼                             ▼

   BEFORE FLOOD                   FLOOD/EVENT
   Sentinel-1                     Sentinel-1

   29 Jul 2026                    10 Aug 2026

   pre_flood_                     post_flood_
   20260729.tif                   20260810.tif

   VV + VH                        VV + VH
          │                             │
          └──────────────┬──────────────┘
                         │
                         ▼
                  Change Detection
                         +
                         │
                         ▼
                  NRSC Flood Label
```

## In short

The three most important data files are:

```text
kerala_flood_09082026.geojson
    ↓
NRSC official flood extent / label


imagery/pre_flood_20260729.tif
    ↓
Sentinel-1 image BEFORE flood


imagery/post_flood_20260810.tif
    ↓
Sentinel-1 image DURING/immediately after flood
```

So for the ML/data pipeline, think of it simply as:

```text
INPUT 1 = pre_flood_20260729.tif

INPUT 2 = post_flood_20260810.tif

LABEL   = kerala_flood_09082026.geojson
```

The next logical stage is to **clip/rasterize the NRSC GeoJSON to exactly the same 10 × 10 km TIFF extent**, giving us something like `flood_mask.tif`. Then all three datasets will be spatially aligned and ready for pixel-level comparison or model training.
