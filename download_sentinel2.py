import os
import requests
#import dotenv
#load_dotenv()

# ============================================================
# CONFIG
# ============================================================

LAT = 9.764188285
LON = 76.447798435

# EXACT SAME AOI USED FOR SENTINEL-1
BBOX = [
    76.40222266993045,   # West
    9.719272726250448,   # South
    76.49337420006954,   # East
    9.80910384374955,    # North
]

# Selected Sentinel-2 acquisitions
PRE_DATE = "2026-07-28"
FLOOD_DATE = "2026-08-10"

# 10 m Sentinel-2 RGB bands.
# 1024x1024 is close to the dimensions of our ~10 km AOI.
WIDTH = 1024
HEIGHT = 1024

CLIENT_ID = os.environ.get("CDSE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("CDSE_CLIENT_SECRET")

if not CLIENT_ID or not CLIENT_SECRET:
    raise RuntimeError(
        "Set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET first."
    )


TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/"
    "auth/realms/CDSE/protocol/openid-connect/token"
)

PROCESS_URL = (
    "https://sh.dataspace.copernicus.eu/api/v1/process"
)


# ============================================================
# AUTHENTICATION
# ============================================================

def get_token():

    print("Getting Copernicus access token...")

    r = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
        timeout=60,
    )

    if not r.ok:
        print(r.text)
        r.raise_for_status()

    print("Authentication successful.")

    return r.json()["access_token"]


# ============================================================
# EVALSCRIPT
#
# B04 = Red
# B03 = Green
# B02 = Blue
#
# We return FLOAT32 reflectance rather than a rendered JPEG.
# This means the GeoTIFF remains useful for analysis.
# ============================================================

EVALSCRIPT = """
//VERSION=3

function setup() {
    return {
        input: [{
            bands: [
                "B04",
                "B03",
                "B02",
                "SCL",
                "dataMask"
            ],
            units: [
                "REFLECTANCE",
                "REFLECTANCE",
                "REFLECTANCE",
                "DN",
                "DN"
            ]
        }],

        output: {
            bands: 5,
            sampleType: "FLOAT32"
        }
    };
}

function evaluatePixel(sample) {
    return [
        sample.B04,
        sample.B03,
        sample.B02,
        sample.SCL,
        sample.dataMask
    ];
}
"""

# EVALSCRIPT = """
# //VERSION=3

# function setup() {
#     return {
#         input: [{
#             bands: [
#                 "B04",
#                 "B03",
#                 "B02",
#                 "SCL",
#                 "dataMask"
#             ],
#             units: "REFLECTANCE"
#         }],

#         output: {
#             bands: 5,
#             sampleType: "FLOAT32"
#         }
#     };
# }

# function evaluatePixel(sample) {

#     return [
#         sample.B04,
#         sample.B03,
#         sample.B02,
#         sample.SCL,
#         sample.dataMask
#     ];
# }
# """


# ============================================================
# DOWNLOAD
# ============================================================

def download_image(token, date, filename):

    print()
    print("=" * 65)
    print("Sentinel-2:", date)
    print("Output    :", filename)
    print("=" * 65)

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
                    "type": "sentinel-2-l2a",

                    "dataFilter": {

                        # Exact acquisition day
                        "timeRange": {
                            "from": f"{date}T00:00:00Z",
                            "to": f"{date}T23:59:59Z",
                        },

                        # Do NOT reject the Aug 10 scene based
                        # on its overall 83.62% cloud value.
                        "maxCloudCoverage": 100,

                        "mosaickingOrder": "mostRecent",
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

    r = requests.post(
        PROCESS_URL,
        headers=headers,
        json=payload,
        timeout=300,
    )

    print("HTTP:", r.status_code)
    print("Content-Type:", r.headers.get("Content-Type"))

    if not r.ok:
        print(r.text[:5000])
        r.raise_for_status()

    with open(filename, "wb") as f:
        f.write(r.content)

    print(
        f"Saved: {filename} "
        f"({len(r.content)/1024/1024:.2f} MB)"
    )


# ============================================================
# MAIN
# ============================================================

os.makedirs("optical", exist_ok=True)

token = get_token()

download_image(
    token,
    PRE_DATE,
    "optical/pre_flood_s2_20260728.tif",
)

download_image(
    token,
    FLOOD_DATE,
    "optical/flood_s2_20260810.tif",
)

print()
print("=" * 65)
print("DONE")
print("=" * 65)

print("""
Sentinel-2 files:

PRE:
optical/pre_flood_s2_20260728.tif

FLOOD:
optical/flood_s2_20260810.tif

Bands:
1 = Red   (B04)
2 = Green (B03)
3 = Blue  (B02)
4 = SCL
5 = dataMask
""")
