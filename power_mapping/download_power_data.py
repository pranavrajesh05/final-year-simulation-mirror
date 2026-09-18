#!/usr/bin/env python3
"""Download and extract public indian_power_infra GeoJSONL releases."""

from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import shutil
import sys

import py7zr
import requests


API_URL = "https://api.github.com/repos/ramSeraph/indian_power_infra/releases"
RELEASE_TAGS = {"transformers", "power-stations", "power-sources", "power-lines"}
FALLBACK_ASSETS = {
    "transformers": ["Bharatmaps_REC_Transformers.geojsonl.7z"],
    "power-stations": [
        "Bharatmaps_REC_Power_Sub_Stations.geojsonl.7z",
        "GatiShakti_Power_Sub_stations.geojsonl.7z",
    ],
    "power-sources": [
        "Vedas_Ethanol_Plants.geojsonl.7z",
        "Vedas_Oil_Refineries.geojsonl.7z",
        "Vedas_Oil_Wells.geojsonl.7z",
        "Vedas_Power_Plants.geojsonl.7z",
        "Vedas_Solar_Panels_AI_2018.geojsonl.7z",
        "Vedas_Solar_Panels_AI_2023.geojsonl.7z",
        "Vedas_Solar_Panel_Areas.geojsonl.7z",
        "Vedas_Solar_Power_Plants.geojsonl.7z",
        "Vedas_Wind_Farms.geojsonl.7z",
    ],
    "power-lines": [
        "Bharatmaps_REC_Power_Line_Connections.geojsonl.7z",
        "GatiShakti_Power_Transmission_Lines.geojsonl.7z",
        "GatiShakti_Power_Transmission_Towers.geojsonl.7z",
        "NCOG_SOI_Power_lines.geojsonl.7z",
        "NCOG_SOI_Power_line_pylons.geojsonl.7z",
        "SOI_Power_Lines.geojsonl.7z",
        "Vedas_Power_Transmission_Lines.geojsonl.7z",
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download all GeoJSONL assets needed for flood/power mapping."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "data" / "raw",
    )
    parser.add_argument("--force", action="store_true", help="Download existing files again.")
    return parser.parse_args()


def safe_extract(archive: Path, destination: Path) -> list[str]:
    with py7zr.SevenZipFile(archive) as handle:
        names = handle.getnames()
        for name in names:
            member = PurePosixPath(name)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError(f"Unsafe archive member: {name}")
        handle.extractall(destination)
    return names


def download(session: requests.Session, url: str, target: Path, expected_size: int) -> None:
    partial = target.with_suffix(target.suffix + ".part")
    with session.get(url, stream=True, timeout=(20, 180)) as response:
        response.raise_for_status()
        with partial.open("wb") as output:
            shutil.copyfileobj(response.raw, output, length=1024 * 1024)
    actual_size = partial.stat().st_size
    if expected_size and actual_size != expected_size:
        partial.unlink(missing_ok=True)
        raise IOError(f"Size mismatch for {target.name}: {actual_size} != {expected_size}")
    partial.replace(target)


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["User-Agent"] = "final-year-simulation-power-mapper/1.0"

    selected = []
    try:
        response = session.get(API_URL, params={"per_page": 20}, timeout=30)
        response.raise_for_status()
        releases = response.json()
        for release in releases:
            if release.get("tag_name") not in RELEASE_TAGS:
                continue
            for asset in release.get("assets", []):
                if asset["name"].endswith(".geojsonl.7z"):
                    selected.append((release, asset))
    except requests.RequestException as exc:
        print(f"GitHub API unavailable ({exc}); using pinned release manifest.")
        for tag, names in FALLBACK_ASSETS.items():
            release = {"tag_name": tag, "name": tag}
            for name in names:
                selected.append(
                    (
                        release,
                        {
                            "name": name,
                            "size": 0,
                            "browser_download_url": (
                                "https://github.com/ramSeraph/indian_power_infra/"
                                f"releases/download/{tag}/{name}"
                            ),
                        },
                    )
                )

    if not selected:
        raise RuntimeError("No matching release assets were returned by GitHub.")

    manifest = []
    for release, asset in selected:
        category_dir = args.output_dir / release["tag_name"]
        category_dir.mkdir(parents=True, exist_ok=True)
        archive = category_dir / asset["name"]
        extracted_name = asset["name"][:-3]
        extracted = category_dir / extracted_name
        if args.force or not archive.exists():
            size_label = f" ({asset['size'] / 1048576:.2f} MiB)" if asset["size"] else ""
            print(f"Downloading {asset['name']}{size_label}")
            download(session, asset["browser_download_url"], archive, asset["size"])
        else:
            print(f"Using cached {archive}")

        if args.force or not extracted.exists():
            print(f"Extracting {archive.name}")
            names = safe_extract(archive, category_dir)
        else:
            names = [extracted.name]

        manifest.append(
            {
                "release_tag": release["tag_name"],
                "release_name": release.get("name"),
                "asset_name": asset["name"],
                "download_url": asset["browser_download_url"],
                "size": asset["size"],
                "extracted_members": names,
            }
        )

    manifest_path = args.output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Ready: {len(manifest)} datasets; manifest at {manifest_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (requests.RequestException, OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
