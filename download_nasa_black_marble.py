"""Download and summarize NASA Black Marble VNP46A2 for Puerto Rico.

Usage:
  export NASA_EARTHDATA_TOKEN='paste-token-here'
  python download_nasa_black_marble.py

The token stays in your terminal environment; never paste it into this file or
commit it. The script samples one 500m VNP46A2 tile (h11v07) per day, computes
its valid-pixel mean radiance, and normalizes each day to 17 Sep 2017.
"""

from __future__ import annotations

import argparse
import os
import re
from datetime import date, timedelta
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
BASE_URL = "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/VNP46A2"
TILE = "h11v07"  # Puerto Rico tile cited in Román et al. (2019)
# Puerto Rico bounding box, used to avoid averaging ocean/nearby islands.
PR_BOUNDS = {"west": -67.30, "east": -65.20, "south": 17.85, "north": 18.55}


def find_filename(session: requests.Session, when: date) -> str | None:
    year, doy = when.year, when.timetuple().tm_yday
    url = f"{BASE_URL}/{year}/{doy:03d}/"
    response = session.get(url, timeout=60)
    response.raise_for_status()
    match = re.search(rf"(VNP46A2\.A{year}{doy:03d}\.{TILE}\.\d+\.\d+\.h5)", response.text)
    return match.group(1) if match else None


def locate_ntl_dataset(handle: h5py.File) -> h5py.Dataset:
    matches: list[h5py.Dataset] = []
    def visitor(_name: str, item: object) -> None:
        if isinstance(item, h5py.Dataset) and "Gap_Filled_DNB_BRDF-Corrected_NTL" in item.name:
            matches.append(item)
    handle.visititems(visitor)
    if not matches:
        raise KeyError("Gap-filled Black Marble NTL dataset was not found in this file.")
    return matches[0]


def puerto_rico_mean_radiance(path: Path) -> float:
    with h5py.File(path, "r") as handle:
        dataset = locate_ntl_dataset(handle)
        values = dataset[...].astype(float)
        # VNP46 10° geographic tiles: h11 spans -70°..-60°, v07 spans 20°..10°.
        height, width = values.shape
        row0 = int((20.0 - PR_BOUNDS["north"]) / 10.0 * height)
        row1 = int((20.0 - PR_BOUNDS["south"]) / 10.0 * height)
        col0 = int((PR_BOUNDS["west"] + 70.0) / 10.0 * width)
        col1 = int((PR_BOUNDS["east"] + 70.0) / 10.0 * width)
        values = values[row0:row1, col0:col1]
        fill = dataset.attrs.get("_FillValue", 65535)
        valid = values[(values > 0) & (values != float(fill))]
        if valid.size == 0:
            return float("nan")
        scale = float(dataset.attrs.get("scale_factor", 1.0))
        offset = float(dataset.attrs.get("add_offset", 0.0))
        return float(valid.mean() * scale + offset)


def download_file(session: requests.Session, when: date, output: Path) -> Path | None:
    filename = find_filename(session, when)
    if not filename:
        return None
    url = f"{BASE_URL}/{when.year}/{when.timetuple().tm_yday:03d}/{filename}"
    response = session.get(url, timeout=180)
    response.raise_for_status()
    if response.content[:20].lower().startswith(b"<!doctype html"):
        raise PermissionError("NASA rejected the token. Generate a new Earthdata token and try again.")
    output.write_bytes(response.content)
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2017-09-20")
    parser.add_argument("--end", default="2018-03-20")
    parser.add_argument("--baseline", default="2017-09-17")
    parser.add_argument("--step-days", type=int, default=1, help="Use 7 first for a fast test; use 1 for daily data.")
    parser.add_argument("--keep-raw", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "nasa_black_marble_pr_daily.csv")
    args = parser.parse_args()
    token = os.getenv("NASA_EARTHDATA_TOKEN")
    
    if not token:
        raise SystemExit("Set NASA_EARTHDATA_TOKEN first. See NASA_TOKEN_SETUP.md.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    raw_dir = args.out.parent / "raw_vnp46a2"
    raw_dir.mkdir(exist_ok=True)
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}"})
    baseline_date = date.fromisoformat(args.baseline)
    temp = raw_dir / "baseline.h5"
    fetched = download_file(session, baseline_date, temp)
    if not fetched:
        raise RuntimeError("Baseline observation is unavailable.")
    baseline = puerto_rico_mean_radiance(fetched)
    if not args.keep_raw:
        fetched.unlink()
    rows = []
    current, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    while current <= end:
        local = raw_dir / f"{current.isoformat()}.h5"
        try:
            fetched = download_file(session, current, local)
            radiance = puerto_rico_mean_radiance(fetched) if fetched else float("nan")
            if fetched and not args.keep_raw:
                fetched.unlink()
            rows.append({"date": current.isoformat(), "mean_gap_filled_ntl_radiance": radiance, "relative_recovery_pct": 100 * radiance / baseline if np.isfinite(radiance) else np.nan, "tile": TILE, "product": "VNP46A2 Collection 2"})
            print(current, "ok" if np.isfinite(radiance) else "missing")
        except Exception as error:
            print(current, "failed:", error)
            rows.append({"date": current.isoformat(), "mean_gap_filled_ntl_radiance": np.nan, "relative_recovery_pct": np.nan, "tile": TILE, "product": "VNP46A2 Collection 2"})
        current += timedelta(days=args.step_days)
    pd.DataFrame(rows).to_csv(args.out, index=False)
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
