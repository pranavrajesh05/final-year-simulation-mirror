import requests
from datetime import datetime

LAT = 9.764188285
LON = 76.447798435

STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"

# Search a wider period because optical images may be cloudy.
START = "2026-07-15T00:00:00Z"
END   = "2026-08-20T23:59:59Z"

payload = {
    "collections": ["sentinel-2-l2a"],

    # STAC uses [longitude, latitude]
    "intersects": {
        "type": "Point",
        "coordinates": [LON, LAT]
    },

    "datetime": f"{START}/{END}",

    "limit": 100
}

print("Searching Sentinel-2 L2A...")
print("Coordinate:", LAT, LON)
print("Period:", START, "->", END)
print()

r = requests.post(
    STAC_URL,
    json=payload,
    timeout=120
)

r.raise_for_status()

data = r.json()
features = data.get("features", [])

print("Products found:", len(features))
print()

products = []

for f in features:

    props = f.get("properties", {})

    date = props.get("datetime")
    cloud = props.get("eo:cloud_cover")

    products.append({
        "id": f.get("id"),
        "date": date,
        "cloud": cloud,
        "feature": f
    })


# Sort chronologically
products.sort(
    key=lambda x: x["date"] or ""
)


print("=" * 80)
print("AVAILABLE SENTINEL-2 IMAGES")
print("=" * 80)

for p in products:

    print()
    print("Date :", p["date"])
    print("Cloud:", p["cloud"], "%")
    print("ID   :", p["id"])


# -------------------------------------------------------
# Best image BEFORE flood
#
# Prefer dates before Aug 9.
# -------------------------------------------------------

event = datetime.fromisoformat(
    "2026-08-09T18:00:00+00:00"
)

before = []
during = []

for p in products:

    if not p["date"]:
        continue

    dt = datetime.fromisoformat(
        p["date"].replace("Z", "+00:00")
    )

    cloud = p["cloud"]

    if cloud is None:
        cloud = 100

    if dt < event:

        before.append(
            (cloud, abs((event - dt).total_seconds()), p)
        )

    # Flood-period window
    if (
        datetime.fromisoformat(
            "2026-08-08T00:00:00+00:00"
        )
        <= dt
        <=
        datetime.fromisoformat(
            "2026-08-13T23:59:59+00:00"
        )
    ):

        during.append(
            (cloud, abs((dt - event).total_seconds()), p)
        )


print()
print("=" * 80)


if before:

    # Lowest cloud first, then nearest date
    before.sort(
        key=lambda x: (x[0], x[1])
    )

    p = before[0][2]

    print("\nBEST PRE-FLOOD OPTICAL IMAGE")
    print("----------------------------")
    print("Date :", p["date"])
    print("Cloud:", p["cloud"], "%")
    print("ID   :", p["id"])

else:

    print("No pre-flood Sentinel-2 image found.")


if during:

    during.sort(
        key=lambda x: (x[0], x[1])
    )

    p = during[0][2]

    print("\nBEST FLOOD-PERIOD OPTICAL IMAGE")
    print("--------------------------------")
    print("Date :", p["date"])
    print("Cloud:", p["cloud"], "%")
    print("ID   :", p["id"])

else:

    print("\nNo Sentinel-2 image found during flood window.")
