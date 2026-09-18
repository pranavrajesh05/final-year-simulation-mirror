import requests
import json

WFS_URL = "https://ndem.nrsc.gov.in/geoserver_v3_50d/wfs"
LAYER = "ndem50d:klflood50dsc09082026_1800hrs"

params = {
    "service": "WFS",
    "version": "1.1.0",
    "request": "GetFeature",
    "typeName": LAYER,
    "outputFormat": "application/json",
    "srsName": "EPSG:4326",
}

print("Downloading flood layer:")
print(LAYER)
print()

r = requests.get(WFS_URL, params=params, timeout=180)

print("HTTP:", r.status_code)
print("Content-Type:", r.headers.get("Content-Type"))
print("Size:", len(r.content), "bytes")

r.raise_for_status()

data = r.json()

features = data.get("features", [])

print("Total flood features:", len(features))

if not features:
    print("Layer returned no features.")
    raise SystemExit()

# --------------------------------------------------
# Save entire flood layer
# --------------------------------------------------

output = "kerala_flood_09082026.geojson"

with open(output, "w") as f:
    json.dump(data, f)

print("Saved:", output)

# --------------------------------------------------
# Calculate overall coordinate bounds ourselves
# --------------------------------------------------

coordinates = []


def collect_coords(obj):
    if isinstance(obj, list):

        # coordinate pair [lon, lat]
        if (
            len(obj) >= 2
            and isinstance(obj[0], (int, float))
            and isinstance(obj[1], (int, float))
        ):
            coordinates.append((obj[0], obj[1]))

        else:
            for x in obj:
                collect_coords(x)


for feature in features:

    geometry = feature.get("geometry")

    if geometry:
        collect_coords(geometry.get("coordinates", []))


if coordinates:

    lons = [x[0] for x in coordinates]
    lats = [x[1] for x in coordinates]

    print()
    print("Flood extent:")
    print("West :", min(lons))
    print("East :", max(lons))
    print("South:", min(lats))
    print("North:", max(lats))

    print()
    print("Approx center:")
    print(
        (min(lats) + max(lats)) / 2,
        (min(lons) + max(lons)) / 2
    )

# --------------------------------------------------
# Print first feature
# --------------------------------------------------

print()
print("Example feature properties:")

print(
    json.dumps(
        features[0].get("properties", {}),
        indent=2
    )
)
