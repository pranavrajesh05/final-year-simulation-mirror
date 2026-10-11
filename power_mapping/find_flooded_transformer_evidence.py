#!/usr/bin/env python3
"""Storage-safe statewide search for directly flooded transformers/substations.

Only one release archive is present at a time.  National raw files are scanned
line-by-line, compact Kerala flood intersections are retained, and the temporary
archive/extraction is deleted when each source finishes.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path, PurePosixPath

import py7zr
import requests
from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.prepared import prep


API_URL = "https://api.github.com/repos/ramSeraph/indian_power_infra/releases"
RELEVANT_TAGS = {"transformers", "power-stations"}
FALLBACK = {
    "transformers": ["Bharatmaps_REC_Transformers.geojsonl.7z"],
    "power-stations": [
        "Bharatmaps_REC_Power_Sub_Stations.geojsonl.7z",
        "GatiShakti_Power_Sub_stations.geojsonl.7z",
    ],
}


def args() -> argparse.Namespace:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flood", type=Path, default=root / "kerala_flood_09082026.geojson")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "integration_data" /
                        "transformer_substation_evidence_candidates.geojson")
    parser.add_argument("--min-free-gb", type=float, default=8.0)
    parser.add_argument("--max-archive-mb", type=float, default=750.0)
    parser.add_argument("--list-only", action="store_true")
    return parser.parse_args()


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / (1024 ** 3)


def release_assets() -> list[dict]:
    session = requests.Session()
    session.headers["User-Agent"] = "final-year-geo-grid-integration/1.0"
    try:
        response = session.get(API_URL, params={"per_page": 20}, timeout=30)
        response.raise_for_status()
        selected = []
        for release in response.json():
            tag = release.get("tag_name")
            if tag not in RELEVANT_TAGS:
                continue
            for asset in release.get("assets", []):
                if asset["name"].endswith(".geojsonl.7z"):
                    selected.append({"tag": tag, **asset})
        if selected:
            return selected
    except requests.RequestException:
        pass
    return [
        {"tag": tag, "name": name, "size": 0,
         "browser_download_url": f"https://github.com/ramSeraph/indian_power_infra/releases/download/{tag}/{name}"}
        for tag, names in FALLBACK.items() for name in names
    ]


def tags(properties: dict) -> dict[str, str]:
    return dict(re.findall(r'"([^"]+)"=>"([^"]*)"', str(properties.get("other_tags") or "")))


def role(properties: dict, filename: str) -> tuple[str, bool, str | None]:
    power = tags(properties).get("power")
    if power == "transformer":
        return "power_transformer", True, None
    if power == "substation":
        return "substation", True, None
    if "Transformers" in filename or "transformer" in filename.lower():
        if "dtrcount" in properties or any(str(key).startswith("dtr_") for key in properties):
            return "distribution_transformer_aggregate", False, "town-level aggregate"
        return "power_transformer", True, None
    return "substation", True, None


def safe_extract(archive: Path, directory: Path) -> None:
    with py7zr.SevenZipFile(archive) as handle:
        for name in handle.getnames():
            member = PurePosixPath(name)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError(f"Unsafe archive member: {name}")
        handle.extractall(directory)


def main() -> int:
    options = args()
    assets = release_assets()
    print(json.dumps([{"tag": a["tag"], "name": a["name"], "size_mb": round(a.get("size", 0) / 1048576, 2)}
                      for a in assets], indent=2))
    if options.list_only:
        return 0

    flood_doc = json.loads(options.flood.read_text())
    flood = unary_union([shape(feature["geometry"]) for feature in flood_doc["features"]])
    prepared = prep(flood)
    candidates = []
    skipped_aggregates = 0

    for asset in assets:
        size_mb = asset.get("size", 0) / 1048576
        if size_mb and size_mb > options.max_archive_mb:
            print(f"Skipping {asset['name']}: {size_mb:.1f} MB exceeds configured archive limit")
            continue
        if free_gb(options.output.parent) < options.min_free_gb:
            raise RuntimeError(f"Free space below {options.min_free_gb:.1f} GB safety floor")
        with tempfile.TemporaryDirectory(prefix="grid-evidence-") as temp_name:
            temp = Path(temp_name)
            archive = temp / asset["name"]
            print(f"Downloading one-at-a-time: {asset['name']} ({size_mb:.1f} MB reported)")
            with requests.get(asset["browser_download_url"], stream=True, timeout=(30, 300)) as response:
                response.raise_for_status()
                with archive.open("wb") as output:
                    shutil.copyfileobj(response.raw, output, length=1024 * 1024)
            safe_extract(archive, temp)
            for path in temp.rglob("*.geojsonl"):
                with path.open(encoding="utf-8") as handle:
                    for line_number, line in enumerate(handle, 1):
                        try:
                            feature = json.loads(line)
                            geometry = shape(feature.get("geometry"))
                        except Exception:
                            continue
                        if geometry.is_empty or not prepared.intersects(geometry):
                            continue
                        props = feature.get("properties") or {}
                        asset_role, eligible, reason = role(props, path.name)
                        if not eligible:
                            skipped_aggregates += 1
                            continue
                        source_id = feature.get("id") or props.get("objectid") or line_number
                        candidates.append({
                            "type": "Feature",
                            "geometry": mapping(geometry),
                            "properties": {
                                "asset_id": f"{path.name}:{source_id}",
                                "asset_role": asset_role,
                                "source_dataset": path.name,
                                "exact_flood_intersection": True,
                                "scenario_eligible": True,
                                "exclusion_reason": reason,
                                **{str(k): v for k, v in props.items()
                                   if v is None or isinstance(v, (str, int, float, bool))},
                            },
                        })
            print(f"Finished {asset['name']}; temporary archive and extraction will now be removed")

    options.output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "type": "FeatureCollection",
        "metadata": {
            "authority": "Direct intersection with statewide NRSC flood geometry",
            "skipped_aggregate_records": skipped_aggregates,
            "candidate_count": len(candidates),
        },
        "features": candidates,
    }
    options.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Saved {len(candidates)} compact candidates to {options.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
