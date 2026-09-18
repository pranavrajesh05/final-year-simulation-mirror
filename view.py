import rasterio
import numpy as np
from PIL import Image
from pathlib import Path


# ============================================================
# FILES
# ============================================================

PRE_FILE = "imagery/pre_flood_20260729.tif"
POST_FILE = "imagery/post_flood_20260810.tif"

OUTPUT_DIR = Path("imagery/processed")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# READ SENTINEL-1
# ============================================================

def read_sar(path):

    with rasterio.open(path) as src:

        vv = src.read(1).astype(np.float32)
        vh = src.read(2).astype(np.float32)
        mask = src.read(3).astype(np.uint8)

        print(f"\nReading: {path}")
        print("Shape:", vv.shape)
        print("CRS:", src.crs)
        print("Bounds:", src.bounds)

    return vv, vh, mask


# ============================================================
# LINEAR -> dB
# ============================================================

def to_db(data):

    data = np.maximum(
        data,
        1e-10
    )

    return 10.0 * np.log10(data)


# ============================================================
# NORMALIZE SAR FOR IMAGE
# ============================================================

def normalize_sar(
    db,
    mask,
    min_db,
    max_db
):

    normalized = (
        db - min_db
    ) / (
        max_db - min_db
    )

    normalized = np.clip(
        normalized,
        0,
        1
    )

    normalized[mask == 0] = 0

    return normalized


# ============================================================
# SAVE GRAYSCALE IMAGE
# ============================================================

def save_gray(data, output_path):

    image = (
        np.clip(data, 0, 1) * 255
    ).astype(np.uint8)

    Image.fromarray(
        image,
        mode="L"
    ).save(output_path)

    print("Saved:", output_path)
    print(
        "Output dimensions:",
        image.shape[1],
        "x",
        image.shape[0]
    )


# ============================================================
# READ
# ============================================================

pre_vv, pre_vh, pre_mask = read_sar(
    PRE_FILE
)

post_vv, post_vh, post_mask = read_sar(
    POST_FILE
)


# ============================================================
# CONVERT TO dB
# ============================================================

pre_vv_db = to_db(pre_vv)
pre_vh_db = to_db(pre_vh)

post_vv_db = to_db(post_vv)
post_vh_db = to_db(post_vh)


# ============================================================
# NORMALIZE
#
# IMPORTANT:
# Same ranges are used for PRE and POST.
#
# Do NOT independently stretch pre/post images because that
# would change their radiometric relationship.
# ============================================================

pre_vv_img = normalize_sar(
    pre_vv_db,
    pre_mask,
    -25,
    0
)

post_vv_img = normalize_sar(
    post_vv_db,
    post_mask,
    -25,
    0
)


pre_vh_img = normalize_sar(
    pre_vh_db,
    pre_mask,
    -30,
    -5
)

post_vh_img = normalize_sar(
    post_vh_db,
    post_mask,
    -30,
    -5
)


# ============================================================
# SAVE PURE IMAGES
# ============================================================

save_gray(
    pre_vv_img,
    OUTPUT_DIR / "pre_flood_VV.png"
)

save_gray(
    post_vv_img,
    OUTPUT_DIR / "flood_VV.png"
)

save_gray(
    pre_vh_img,
    OUTPUT_DIR / "pre_flood_VH.png"
)

save_gray(
    post_vh_img,
    OUTPUT_DIR / "flood_VH.png"
)


print("\nDone.")

print(f"""
Outputs:

{OUTPUT_DIR}/pre_flood_VV.png
{OUTPUT_DIR}/flood_VV.png

{OUTPUT_DIR}/pre_flood_VH.png
{OUTPUT_DIR}/flood_VH.png
""")