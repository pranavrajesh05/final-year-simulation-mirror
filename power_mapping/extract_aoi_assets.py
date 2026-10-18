#!/usr/bin/env python3
"""Download public OSM power infrastructure for any event bbox and intersect with flood polygons.

For any ingested event whose manifest.json exists, this script:
1. Queries the Overpass API for power lines, substations, transformers and generators
   within the event's bounding box.
2. Intersects each asset geometry with the union of all NRSC flood polygons for that event.
3. Detects parallel/adjacent exposed corridors using Hausdorff distance.
4. Saves events/{event_id}/exposure_bundle.geojson and exposure_summary.json.
5. Sets simulation_ready: true in the manifest if at least one eligible two-line corridor exists.

Usage:
    /path/to/python power_mapping/extract_aoi_assets.py --event-id <id>
    /path/to/python power_mapping/extract_aoi_assets.py --all   # every event without a bundle
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

import requests
from pyproj import Transformer
from shapely.geometry import mapping, shape, LineString, Point, MultiPolygon
from shapely.ops import transform as transform_geom, unary_union


ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "power_mapping" / "integration_data" / "events"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
FREE_SPACE_ABORT_GB = 8.0


# ── Overpass download ────────────────────────────────────────────────────────

_OVERPASS_QUERY = """
[out:json][timeout:90][bbox:{south},{west},{north},{east}];
(
  way["power"~"^(line|cable|minor_line)$"];
  way["power"="substation"];
  node["power"="substation"];
  node["power"="transformer"];
  node["power"="generator"];
  way["power"="generator"];
);
out geom;
"""


def _free_gb() -> float:
    usage = shutil.disk_usage(EVENTS)
    return usage.free / (1024 ** 3)


def download_overpass(bbox: list[float], retries: int = 3) -> list[dict]:
    west, south, east, north = bbox
    query = _OVERPASS_QUERY.format(south=south, west=west, north=north, east=east).strip()
    for attempt in range(retries):
        try:
            response = requests.post(
                OVERPASS_URL,
                data={"data": query},
                timeout=120,
                headers={"User-Agent": "flood-grid-research/1.0"},
            )
            response.raise_for_status()
            return response.json().get("elements", [])
        except requests.RequestException as exc:
            if attempt == retries - 1:
                raise
            wait = 10 * (attempt + 1)
            print(f"  Overpass attempt {attempt + 1} failed ({exc}); retrying in {wait}s …", file=sys.stderr)
            time.sleep(wait)
    return []


# ── OSM → GeoJSON conversion ─────────────────────────────────────────────────

def _osm_role(tags: dict) -> tuple[str, bool]:
    """Return (role, scenario_eligible) from OSM tags."""
    power = tags.get("power", "")
    if power in ("line", "cable", "minor_line"):
        return "transmission_line", True
    if power == "substation":
        return "substation", True
    if power == "transformer":
        return "power_transformer", True
    if power == "generator":
        return "generator", True
    return "unknown", False


def _way_geom(element: dict) -> dict | None:
    nodes = element.get("geometry", [])
    if len(nodes) < 2:
        return None
    coords = [[n["lon"], n["lat"]] for n in nodes]
    if coords[0] == coords[-1] and len(coords) >= 4:
        return {"type": "Polygon", "coordinates": [coords]}
    return {"type": "LineString", "coordinates": coords}


def _node_geom(element: dict) -> dict | None:
    lat, lon = element.get("lat"), element.get("lon")
    if lat is None or lon is None:
        return None
    return {"type": "Point", "coordinates": [lon, lat]}


def osm_to_features(elements: list[dict], event_id: str) -> list[dict]:
    features = []
    for element in elements:
        tags = element.get("tags") or {}
        role, eligible = _osm_role(tags)
        if role == "unknown":
            continue
        etype = element["type"]
        if etype == "way":
            geom = _way_geom(element)
        elif etype == "node":
            geom = _node_geom(element)
        else:
            continue
        if geom is None:
            continue
        asset_id = f"osm_{etype}_{element['id']}"
        features.append({
            "type": "Feature",
            "geometry": geom,
            "properties": {
                "asset_id": asset_id,
                "osm_id": element["id"],
                "osm_type": etype,
                "asset_type": role.replace("_", " "),
                "asset_role": role,
                "source_dataset": "OpenStreetMap/Overpass",
                "event_id": event_id,
                "name": tags.get("name") or tags.get("ref") or "",
                "voltage": tags.get("voltage") or "",
                "operator": tags.get("operator") or "",
                "other_tags": json.dumps(tags, separators=(",", ":")),
            },
        })
    return features


# ── Intersection + corridor detection ────────────────────────────────────────

def build_exposure_bundle(event_id: str, verbose: bool = True) -> dict:
    event_dir = EVENTS / event_id
    manifest_path = event_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"No manifest at {manifest_path}")

    manifest = json.loads(manifest_path.read_text())
    bbox = manifest["bbox"]  # [west, south, east, north]

    if _free_gb() < FREE_SPACE_ABORT_GB:
        raise RuntimeError(
            f"Only {_free_gb():.1f} GB free — aborting to protect storage. "
            f"Need at least {FREE_SPACE_ABORT_GB} GB."
        )

    # Load flood polygon union from all NRSC snapshots for this event
    flood_polys = []
    for snapshot in manifest.get("nrsc_snapshots", []):
        geojson_path = event_dir / snapshot["path"]
        if geojson_path.exists():
            data = json.loads(geojson_path.read_text())
            for feature in data.get("features", []):
                try:
                    flood_polys.append(shape(feature["geometry"]))
                except Exception:
                    continue
    if not flood_polys:
        raise ValueError(f"No NRSC flood polygons found for event {event_id!r}")

    flood = unary_union(flood_polys)
    if verbose:
        print(f"  Flood union: {len(flood_polys)} source polygons → {flood.geom_type}")

    # Download OSM assets for the event bbox
    if verbose:
        print(f"  Querying Overpass for power infrastructure in bbox {bbox} …")
    elements = download_overpass(bbox)
    if verbose:
        print(f"  {len(elements)} OSM elements returned")

    features = osm_to_features(elements, event_id)
    if verbose:
        print(f"  {len(features)} parseable assets")

    # Project to UTM for metric distance calculations
    # Pick UTM zone from bbox centre
    centre_lon = (bbox[0] + bbox[2]) / 2
    centre_lat = (bbox[1] + bbox[3]) / 2
    utm_zone = int((centre_lon + 180) / 6) + 1
    hemi = "north" if centre_lat >= 0 else "south"
    epsg = 32600 + utm_zone if hemi == "north" else 32700 + utm_zone
    to_m = Transformer.from_crs(4326, epsg, always_xy=True)
    flood_m = transform_geom(to_m.transform, flood)

    direct_lines: list[tuple[dict, object]] = []
    prepared = []
    for feature in features:
        geom = shape(feature["geometry"])
        geom_m = transform_geom(to_m.transform, geom)
        intersection = geom_m.intersection(flood_m)
        exact = not intersection.is_empty
        total_length = float(geom_m.length) if "Line" in geom.geom_type else None
        flooded_length = float(intersection.length) if total_length is not None else None
        flooded_ratio = flooded_length / total_length if (total_length and total_length > 0) else None
        distance = float(geom_m.distance(flood_m))

        role = feature["properties"]["asset_role"]
        eligible = bool(
            exact
            and role in {"transmission_line", "power_transformer", "substation", "generator"}
        )
        evidence = "EXACT_GEOMETRY" if exact else ("NEARBY" if distance < 2000 else "CONTEXT")

        feature["properties"].update({
            "exact_flood_intersection": exact,
            "flooded_length_m": round(flooded_length, 2) if flooded_length is not None else None,
            "asset_length_m": round(total_length, 2) if total_length is not None else None,
            "flooded_length_ratio": round(flooded_ratio, 6) if flooded_ratio is not None else None,
            "distance_to_flood_m": round(distance, 2),
            "evidence_class": evidence,
            "scenario_eligible": eligible,
            "corridor_group_id": None,
            "flood_source": f"NRSC flood polygons {event_id}",
            "flood_depth_m": None,
            "exclusion_reason": None if eligible else (
                "not in flood zone" if not exact else "unsupported role"
            ),
        })
        prepared.append(feature)
        if eligible and role == "transmission_line":
            direct_lines.append((feature, geom_m))

    # Detect parallel/adjacent corridors by Hausdorff distance ≤ 200 m and length ratio ≥ 0.75
    group_no = 0
    assigned: set[str] = set()
    for i, (left, left_geom) in enumerate(direct_lines):
        left_id = left["properties"]["asset_id"]
        if left_id in assigned:
            continue
        group = [left]
        for right, right_geom in direct_lines[i + 1:]:
            right_id = right["properties"]["asset_id"]
            if right_id in assigned:
                continue
            try:
                length_ratio = min(left_geom.length, right_geom.length) / max(left_geom.length, right_geom.length)
                hausdorff = left_geom.hausdorff_distance(right_geom)
                if length_ratio >= 0.75 and hausdorff <= 200.0:
                    group.append(right)
            except Exception:
                continue
        if len(group) > 1:
            group_no += 1
            group_id = f"{event_id}_CORRIDOR_{group_no}"
            for item in group:
                item["properties"]["corridor_group_id"] = group_id
                assigned.add(item["properties"]["asset_id"])

    # Build the FeatureCollection
    eligible_features = [f for f in prepared if f["properties"]["scenario_eligible"]]
    has_corridor = any(f["properties"].get("corridor_group_id") for f in eligible_features)
    corridor_groups = sorted({
        f["properties"]["corridor_group_id"]
        for f in eligible_features
        if f["properties"].get("corridor_group_id")
    })

    collection = {
        "type": "FeatureCollection",
        "metadata": {
            "event_id": event_id,
            "authority": "Exact geometry is authoritative; NEARBY/CONTEXT is supplementary.",
            "claim": "Exposure evidence from OSM/Overpass, not confirmed physical failure.",
            "crs": "EPSG:4326",
            "bbox": bbox,
            "overpass_elements": len(elements),
            "utm_epsg": epsg,
        },
        "features": prepared,
    }

    bundle_path = event_dir / "exposure_bundle.geojson"
    bundle_path.write_text(json.dumps(collection, indent=2) + "\n")

    summary = {
        "event_id": event_id,
        "assets_total": len(prepared),
        "roles": dict(Counter(f["properties"]["asset_role"] for f in prepared)),
        "exact_intersections": sum(f["properties"]["exact_flood_intersection"] for f in prepared),
        "scenario_eligible_assets": len(eligible_features),
        "eligible_asset_ids": [f["properties"]["asset_id"] for f in eligible_features],
        "corridor_groups": corridor_groups,
        "simulation_ready": has_corridor,
        "direct_power_transformers": sum(
            f["properties"]["asset_role"] == "power_transformer" for f in eligible_features
        ),
        "overpass_elements": len(elements),
        "flood_polygons_used": len(flood_polys),
    }
    summary_path = event_dir / "exposure_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")

    # Update manifest simulation_ready flag
    manifest["simulation_ready"] = has_corridor
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    if verbose:
        print(f"  → {len(eligible_features)} eligible assets, {len(corridor_groups)} corridor groups")
        print(f"  → simulation_ready: {has_corridor}")
        print(f"  Saved: {bundle_path}")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--event-id", help="Specific event ID to process")
    group.add_argument("--all", action="store_true", help="Process all events missing an exposure bundle")
    parser.add_argument("--force", action="store_true", help="Re-extract even if bundle already exists")
    args = parser.parse_args()

    if args.all:
        event_ids = [p.parent.name for p in sorted(EVENTS.glob("*/manifest.json"))]
    else:
        event_ids = [args.event_id]

    for event_id in event_ids:
        bundle = EVENTS / event_id / "exposure_bundle.geojson"
        if bundle.exists() and not args.force:
            print(f"[skip] {event_id} — bundle already exists (use --force to re-extract)")
            continue
        print(f"[extract] {event_id}")
        try:
            summary = build_exposure_bundle(event_id, verbose=True)
            print(json.dumps(summary, indent=2))
        except Exception as exc:
            print(f"  ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
            if not args.all:
                return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
