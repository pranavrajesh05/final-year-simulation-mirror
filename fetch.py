import requests
import json

# ============================================================
# CONFIG
# ============================================================

LAT = 10.0000       # <-- change
LON = 76.0000       # <-- change

# 09 Aug 2026 18:00 flood layer discovered from NDEM
LAYER = "ndem50d:klflood50dsc09082026_1800hrs"

WFS_URL = "https://ndem.nrsc.gov.in/geoserver_v3_50d/wfs"

# radius around coordinate in degrees
# ~0.02 deg ≈ roughly 2 km
RADIUS = 0.02

bbox = (
    LON - RADIUS,
    LAT - RADIUS,
    LON + RADIUS,
    LAT + RADIUS,
)

params = {
    "service": "WFS",
    "version": "1.1.0",
    "request": "GetFeature",
    "typeName": LAYER,
    "outputFormat": "application/json",
    "srsName": "EPSG:4326",
    "bbox": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]},EPSG:4326",
}

print("Querying NRSC flood data...")
print("Coordinate:", LAT, LON)
print("Layer:", LAYER)

r = requests.get(
    WFS_URL,
    params=params,
    timeout=120
)

print("HTTP:", r.status_code)
print("Content-Type:", r.headers.get("Content-Type"))

if not r.ok:
    print(r.text[:2000])
    raise SystemExit("NRSC request failed.")

try:
    data = r.json()
except Exception:
    print(r.text[:3000])
    raise SystemExit("NRSC did not return JSON.")

features = data.get("features", [])

print()
print("Flood polygons found:", len(features))

if features:
    print("✓ Flood data exists around this coordinate")

    with open("nrsc_flood_2026.geojson", "w") as f:
        json.dump(data, f, indent=2)

    print("Saved: nrsc_flood_2026.geojson")

else:
    print("No flood polygons returned around this coordinate.")
