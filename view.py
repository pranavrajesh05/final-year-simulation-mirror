import rasterio
import numpy as np
import matplotlib.pyplot as plt


PRE_FILE = "imagery/pre_flood_20260729.tif"
POST_FILE = "imagery/post_flood_20260810.tif"


def read_sar(path):
    with rasterio.open(path) as src:
        vv = src.read(1).astype(np.float32)
        vh = src.read(2).astype(np.float32)
        mask = src.read(3)

        print(f"\n{path}")
        print("Shape:", vv.shape)
        print("CRS:", src.crs)
        print("Bounds:", src.bounds)
        print("VV range:", np.nanmin(vv), np.nanmax(vv))
        print("VH range:", np.nanmin(vh), np.nanmax(vh))

    return vv, vh, mask


def to_db(data):
    """Convert linear SAR backscatter to dB."""
    data = np.maximum(data, 1e-10)
    return 10 * np.log10(data)


pre_vv, pre_vh, pre_mask = read_sar(PRE_FILE)
post_vv, post_vh, post_mask = read_sar(POST_FILE)

pre_vv_db = to_db(pre_vv)
pre_vh_db = to_db(pre_vh)

post_vv_db = to_db(post_vv)
post_vh_db = to_db(post_vh)


# ---------------------------------------------------------
# PRE-FLOOD VV
# ---------------------------------------------------------

plt.figure(figsize=(8, 8))
plt.imshow(pre_vv_db, cmap="gray", vmin=-25, vmax=0)
plt.title("Pre-Flood Sentinel-1 VV\n29 July 2026")
plt.colorbar(label="Backscatter (dB)")
plt.axis("off")
plt.tight_layout()
plt.savefig("pre_flood_VV.png", dpi=200)
plt.show()


# ---------------------------------------------------------
# POST-FLOOD VV
# ---------------------------------------------------------

plt.figure(figsize=(8, 8))
plt.imshow(post_vv_db, cmap="gray", vmin=-25, vmax=0)
plt.title("Post-Flood Sentinel-1 VV\n10 August 2026")
plt.colorbar(label="Backscatter (dB)")
plt.axis("off")
plt.tight_layout()
plt.savefig("post_flood_VV.png", dpi=200)
plt.show()


# ---------------------------------------------------------
# PRE-FLOOD VH
# ---------------------------------------------------------

plt.figure(figsize=(8, 8))
plt.imshow(pre_vh_db, cmap="gray", vmin=-30, vmax=-5)
plt.title("Pre-Flood Sentinel-1 VH\n29 July 2026")
plt.colorbar(label="Backscatter (dB)")
plt.axis("off")
plt.tight_layout()
plt.savefig("pre_flood_VH.png", dpi=200)
plt.show()


# ---------------------------------------------------------
# POST-FLOOD VH
# ---------------------------------------------------------

plt.figure(figsize=(8, 8))
plt.imshow(post_vh_db, cmap="gray", vmin=-30, vmax=-5)
plt.title("Post-Flood Sentinel-1 VH\n10 August 2026")
plt.colorbar(label="Backscatter (dB)")
plt.axis("off")
plt.tight_layout()
plt.savefig("post_flood_VH.png", dpi=200)
plt.show()
