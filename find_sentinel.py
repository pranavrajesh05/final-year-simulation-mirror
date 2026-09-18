import requests
from datetime import datetime

LAT = 9.764188285
LON = 76.447798435

EVENT_DATE = datetime.fromisoformat("2026-08-09T18:00:00+00:00")

URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"

# Search a reasonably large window around the flood.
# We'll filter GRD products in Python afterward.
filter_query = (
    "Collection/Name eq 'SENTINEL-1' "
    f"and OData.CSC.Intersects(area=geography'SRID=4326;POINT({LON} {LAT})') "
    "and ContentDate/Start gt 2026-07-01T00:00:00.000Z "
    "and ContentDate/Start lt 2026-08-25T23:59:59.999Z"
)

params = {
    "$filter": filter_query,
    "$orderby": "ContentDate/Start asc",
    "$top": 100,
}

print("Searching Copernicus Sentinel-1 catalogue...")
print("Coordinate:", LAT, LON)
print()

r = requests.get(URL, params=params, timeout=120)
r.raise_for_status()

products = r.json()["value"]

# Keep Ground Range Detected products.
products = [
    p for p in products
    if "_GRD" in p["Name"]
]

print("Sentinel-1 GRD products:", len(products))
print()

before = []
after = []

for p in products:

    dt = datetime.fromisoformat(
        p["ContentDate"]["Start"].replace("Z", "+00:00")
    )

    name = p["Name"]

    print(dt.isoformat())
    print(name)
    print("ID:", p["Id"])
    print()

    if dt < EVENT_DATE:
        before.append((dt, p))
    else:
        after.append((dt, p))


print("=" * 70)

if before:
    dt, p = max(before, key=lambda x: x[0])

    print("\nNEAREST BEFORE FLOOD")
    print("--------------------")
    print("Date:", dt)
    print("Name:", p["Name"])
    print("ID:", p["Id"])

else:
    print("\nNo before-flood GRD product found.")


if after:
    dt, p = min(after, key=lambda x: x[0])

    print("\nNEAREST AFTER FLOOD")
    print("-------------------")
    print("Date:", dt)
    print("Name:", p["Name"])
    print("ID:", p["Id"])

else:
    print("\nNo after-flood GRD product found.")
