import rasterio
import numpy as np
from PIL import Image
from pathlib import Path


# ============================================================
# FILES
# ============================================================

PRE_FILE = "optical/pre_flood_s2_20260728.tif"
FLOOD_FILE = "optical/flood_s2_20260810.tif"

OUTPUT_DIR = Path("optical/processed")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# READ SENTINEL-2
# ============================================================

def read_sentinel2(path):
    with rasterio.open(path) as src:
        red = src.read(1).astype(np.float32)      # B04
        green = src.read(2).astype(np.float32)    # B03
        blue = src.read(3).astype(np.float32)     # B02
        mask = src.read(5).astype(np.uint8)       # dataMask

        print(f"\nReading: {path}")
        print("Shape:", red.shape)
        print("CRS:", src.crs)
        print("Bounds:", src.bounds)

    return red, green, blue, mask


# ============================================================
# CREATE NATURAL-COLOR RGB
# ============================================================

def create_rgb(red, green, blue, mask):

    rgb = np.dstack([
        red,
        green,
        blue
    ])

    valid = (
        (mask > 0)
        & np.isfinite(red)
        & np.isfinite(green)
        & np.isfinite(blue)
    )

    if not np.any(valid):
        raise RuntimeError("No valid pixels found.")

    # Calculate stretch independently for each channel.
    # This usually gives better optical visualization than
    # one global RGB percentile.
    output = np.zeros_like(rgb, dtype=np.float32)

    for channel in range(3):

        values = rgb[:, :, channel][valid]

        low = np.percentile(values, 2)
        high = np.percentile(values, 98)

        if high <= low:
            high = low + 1e-6

        stretched = (
            rgb[:, :, channel] - low
        ) / (high - low)

        output[:, :, channel] = np.clip(
            stretched,
            0,
            1
        )

    # Mild gamma correction for natural display
    output = np.power(output, 0.8)

    # Invalid pixels = black
    output[~valid] = 0

    return output


# ============================================================
# SAVE RAW IMAGE ONLY
# ============================================================

def save_rgb(rgb, output_path):

    # Convert [0,1] float -> [0,255] uint8
    image = (
        np.clip(rgb, 0, 1) * 255
    ).astype(np.uint8)

    Image.fromarray(
        image,
        mode="RGB"
    ).save(output_path)

    print("Saved:", output_path)
    print(
        "Output dimensions:",
        image.shape[1],
        "x",
        image.shape[0]
    )


# ============================================================
# PRE FLOOD
# ============================================================

pre_r, pre_g, pre_b, pre_mask = read_sentinel2(
    PRE_FILE
)

pre_rgb = create_rgb(
    pre_r,
    pre_g,
    pre_b,
    pre_mask
)

save_rgb(
    pre_rgb,
    OUTPUT_DIR / "pre_flood.png"
)


# ============================================================
# FLOOD
# ============================================================

flood_r, flood_g, flood_b, flood_mask = read_sentinel2(
    FLOOD_FILE
)

flood_rgb = create_rgb(
    flood_r,
    flood_g,
    flood_b,
    flood_mask
)

save_rgb(
    flood_rgb,
    OUTPUT_DIR / "flood.png"
)


print("\nDone.")

print(f"""
Outputs:

{OUTPUT_DIR}/pre_flood.png
{OUTPUT_DIR}/flood.png
""")