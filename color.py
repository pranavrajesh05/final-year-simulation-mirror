import rasterio
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path


PRE_FILE = "imagery/pre_flood_20260729.tif"
POST_FILE = "imagery/post_flood_20260810.tif"

OUTPUT_DIR = Path("visualizations")
OUTPUT_DIR.mkdir(exist_ok=True)


# ============================================================
# READ SENTINEL-1
# ============================================================

def read_sar(path):

    with rasterio.open(path) as src:

        vv = src.read(1).astype(np.float32)
        vh = src.read(2).astype(np.float32)
        mask = src.read(3)

        print("\n", path)
        print("Shape:", vv.shape)
        print("CRS:", src.crs)
        print("Bounds:", src.bounds)

    return vv, vh, mask


# ============================================================
# LINEAR -> DB
# ============================================================

def to_db(x):

    x = np.maximum(x, 1e-10)

    return 10 * np.log10(x)


# ============================================================
# NORMALIZE FOR DISPLAY
# ============================================================

def normalize(data, low, high):

    data = np.clip(data, low, high)

    return (data - low) / (high - low)


# ============================================================
# CREATE FALSE-COLOR SAR IMAGE
# ============================================================

def sar_rgb(vv, vh, mask):

    vv_db = to_db(vv)
    vh_db = to_db(vh)

    # Display ranges
    vv_norm = normalize(vv_db, -25, 0)
    vh_norm = normalize(vh_db, -30, -5)

    # Ratio helps emphasize surface differences
    ratio_db = vv_db - vh_db
    ratio_norm = normalize(ratio_db, 0, 15)

    #
    # False-color composite
    #
    # R = VV
    # G = VH
    # B = VV/VH ratio
    #

    rgb = np.dstack([
        vv_norm,
        vh_norm,
        ratio_norm
    ])

    rgb = np.clip(rgb, 0, 1)

    # Remove invalid pixels
    rgb[mask == 0] = 0

    return rgb


# ============================================================
# LOAD
# ============================================================

pre_vv, pre_vh, pre_mask = read_sar(PRE_FILE)

post_vv, post_vh, post_mask = read_sar(POST_FILE)


# ============================================================
# BUILD RGB COMPOSITES
# ============================================================

pre_rgb = sar_rgb(
    pre_vv,
    pre_vh,
    pre_mask
)

post_rgb = sar_rgb(
    post_vv,
    post_vh,
    post_mask
)


# ============================================================
# SAVE PRE FLOOD
# ============================================================

plt.figure(figsize=(10, 10))

plt.imshow(pre_rgb)

plt.title(
    "Sentinel-1 SAR False-Color Composite\n"
    "Pre-Flood — 29 July 2026"
)

plt.axis("off")

plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "pre_flood_sar_rgb.png",
    dpi=250,
    bbox_inches="tight"
)

plt.close()


# ============================================================
# SAVE POST FLOOD
# ============================================================

plt.figure(figsize=(10, 10))

plt.imshow(post_rgb)

plt.title(
    "Sentinel-1 SAR False-Color Composite\n"
    "Flood Event — 10 August 2026"
)

plt.axis("off")

plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "post_flood_sar_rgb.png",
    dpi=250,
    bbox_inches="tight"
)

plt.close()


# ============================================================
# CREATE CHANGE IMAGE
# ============================================================

pre_vh_db = to_db(pre_vh)
post_vh_db = to_db(post_vh)

change = post_vh_db - pre_vh_db


plt.figure(figsize=(10, 10))

im = plt.imshow(
    change,
    cmap="RdBu_r",
    vmin=-8,
    vmax=8
)

plt.title(
    "Sentinel-1 VH Backscatter Change\n"
    "29 July → 10 August 2026"
)

plt.colorbar(
    im,
    label="Backscatter change (dB)"
)

plt.axis("off")

plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "flood_change_VH.png",
    dpi=250,
    bbox_inches="tight"
)

plt.close()


# ============================================================
# DONE
# ============================================================

print("\nCreated:")

print(
    OUTPUT_DIR / "pre_flood_sar_rgb.png"
)

print(
    OUTPUT_DIR / "post_flood_sar_rgb.png"
)

print(
    OUTPUT_DIR / "flood_change_VH.png"
)
