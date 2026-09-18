import os
import math
import requests
from dotenv import load_dotenv

load_dotenv()
# ============================================================
# CONFIG
# ============================================================

LAT = 9.764188285
LON = 76.447798435

# NRSC flood observation:
# 09 Aug 2026 18:00

PRE_DATE = "2026-07-29"
POST_DATE = "2026-08-10"

# Size of area around coordinate.
# 5 km radius -> approximately 10 km x 10 km image.
RADIUS_KM = 5

# Output resolution
WIDTH = 1024
HEIGHT = 1024

CLIENT_ID = os.getenv("client_id")
CLIENT_SECRET = os.getenv("client_secret")

if not CLIENT_ID or not CLIENT_SECRET:
    raise RuntimeError(
        "Set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET first."
    )

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/"
    "auth/realms/CDSE/protocol/openid-connect/token"
)

PROCESS_URL = "https://sh.dataspace.copernicus.eu/process/v1"


# ============================================================
# AOI
# ============================================================

def make_bbox(lat, lon, radius_km):

    # Approx conversion
    lat_offset = radius_km / 111.32

    lon_offset = radius_km / (
        111.32 * math.cos(math.radians(lat))
    )

    return [
        lon - lon_offset,
        lat - lat_offset,
        lon + lon_offset,
        lat + lat_offset,
    ]


BBOX = make_bbox(LAT, LON, RADIUS_KM)

print("AOI:")
print("West :", BBOX[0])
print("South:", BBOX[1])
print("East :", BBOX[2])
print("North:", BBOX[3])


# ============================================================
# AUTHENTICATION
# ============================================================

def get_access_token():

    print("\nGetting Copernicus access token...")

    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
        timeout=60,
    )

    if not response.ok:
        print(response.text)
        response.raise_for_status()

    token = response.json()["access_token"]

    print("Authentication successful.")

    return token


# ============================================================
# SENTINEL-1 EVALSCRIPT
# ============================================================

# FLOAT32 preserves SAR values.
#
# Band 1 = VV
# Band 2 = VH
# Band 3 = dataMask
#
# dataMask is useful for identifying pixels where satellite
# data are unavailable.

EVALSCRIPT = """
//VERSION=3

function setup() {
    return {
        input: [{
            bands: ["VV", "VH", "dataMask"]
        }],
        output: {
            bands: 3,
            sampleType: "FLOAT32"
        }
    };
}

function evaluatePixel(sample) {
    return [
        sample.VV,
        sample.VH,
        sample.dataMask
    ];
}
"""


# ============================================================
# DOWNLOAD
# ============================================================

def download_sentinel1(token, date, output_file):

    print("\n======================================")
    print("Downloading:", date)
    print("Output:", output_file)
    print("======================================")

    # Narrow interval around the acquisition date.
    start = f"{date}T00:00:00Z"
    end = f"{date}T23:59:59Z"

    payload = {

        "input": {

            "bounds": {

                "bbox": BBOX,

                "properties": {
                    "crs":
                    "http://www.opengis.net/def/crs/OGC/1.3/CRS84"
                },
            },

            "data": [
                {
                    "type": "sentinel-1-grd",

                    "dataFilter": {

                        "timeRange": {
                            "from": start,
                            "to": end,
                        },

                        # Our products are IW
                        "acquisitionMode": "IW",

                        # VV + VH
                        "polarization": "DV",
                    },

                    "processing": {

                        # Terrain/geometric correction
                        "orthorectify": True,

                        # Backscatter coefficient
                        "backCoeff": "GAMMA0_TERRAIN",
                    },
                }
            ],
        },

        "output": {

            "width": WIDTH,
            "height": HEIGHT,

            "responses": [
                {
                    "identifier": "default",

                    "format": {
                        "type": "image/tiff"
                    },
                }
            ],
        },

        "evalscript": EVALSCRIPT,
    }

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "image/tiff",
    }

    response = requests.post(
        PROCESS_URL,
        headers=headers,
        json=payload,
        timeout=300,
    )

    print("HTTP:", response.status_code)
    print(
        "Content-Type:",
        response.headers.get("Content-Type")
    )

    if not response.ok:

        print("\nERROR:")
        print(response.text[:5000])

        response.raise_for_status()

    with open(output_file, "wb") as f:
        f.write(response.content)

    size_mb = len(response.content) / 1024 / 1024

    print(
        f"Saved {output_file} ({size_mb:.2f} MB)"
    )


# ============================================================
# MAIN
# ============================================================

os.makedirs("imagery", exist_ok=True)

token = get_access_token()

download_sentinel1(
    token,
    PRE_DATE,
    "imagery/pre_flood_20260729.tif"
)

download_sentinel1(
    token,
    POST_DATE,
    "imagery/post_flood_20260810.tif"
)

print("\n======================================")
print("DONE")
print("======================================")

print("\nFlood coordinate:")
print("LAT:", LAT)
print("LON:", LON)

print("\nFiles:")

print(
    "PRE : imagery/pre_flood_20260729.tif"
)

print(
    "POST: imagery/post_flood_20260810.tif"
)

print(
    "MASK: kerala_flood_09082026.geojson"
)
