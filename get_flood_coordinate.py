import json
from shapely.geometry import shape

FILE = "kerala_flood_09082026.geojson"

with open(FILE) as f:
    data = json.load(f)

features = data["features"]

print("Flood polygons:", len(features))

# Find a reasonably large polygon rather than an arbitrary tiny one
polygons = []

for feature in features:
    geometry = feature.get("geometry")

    if not geometry:
        continue

    geom = shape(geometry)

    if not geom.is_empty:
        polygons.append((geom.area, geom, feature))

polygons.sort(key=lambda x: x[0], reverse=True)

# Pick largest polygon
area, geom, feature = polygons[0]

# guaranteed to be inside geometry
point = geom.representative_point()

print()
print("Selected flood polygon")
print("----------------------")
print("LAT:", point.y)
print("LON:", point.x)
print("Properties:", feature.get("properties"))

print()
print("Use this coordinate:")
print(f"{point.y},{point.x}")
