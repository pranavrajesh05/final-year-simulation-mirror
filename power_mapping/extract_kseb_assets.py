#!/usr/bin/env python3
"""Extract real KSEB Kerala grid assets exposed by a flood event.

Uses the KSEB PSE static GeoJSON topology layers (downloaded from
pse.kseb.in, version 3.2, as-on 31/03/2026) instead of OSM/Overpass.

Produces the same exposure_bundle.geojson / exposure_summary.json schema
as extract_aoi_assets.py so the rest of the pipeline is unchanged, but
with real KSEB feeder/substation names that appear in the restoration plan
output an electrician can act on.

Usage:
    python extract_kseb_assets.py --event-id wayanad_flood_2024_07
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from shapely.geometry import box, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "power_mapping" / "integration_data" / "events"
KSEB_DIR = ROOT / "power_mapping" / "kseb_topology"

# Voltage class → role mapping
VOLTAGE_ROLE: dict[str, str] = {
    "33": "distribution_line",
    "66": "sub_transmission_line",
    "110": "transmission_line",
    "220": "transmission_line",
    "320": "transmission_line",
    "400": "transmission_line",
}
ELIGIBLE_ROLES = {"transmission_line", "sub_transmission_line"}

FEEDER_LAYERS: list[tuple[str, str]] = [
    ("feeders_400kv.geojson", "400"),
    ("feeders_320kv.geojson", "320"),
    ("feeders_220kv.geojson", "220"),
    ("feeders_110kv.geojson", "110"),
    ("feeders_66kv.geojson", "66"),
    ("feeders_33kv.geojson", "33"),
]


def _safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", text).strip("_")


def _parse_corridor_base(name: str) -> str | None:
    """Strip trailing roman-numeral suffix to get the corridor base name.

    'Areakode -Keezhissery I'   → 'Areakode -Keezhissery'
    'Areakode -Keezhissery II'  → 'Areakode -Keezhissery'
    'Kottiyam -Ambalappuram'    → None  (single circuit, no suffix)
    """
    m = re.search(r"\s+(I{1,3}|IV|VI{0,3}|IX|X)$", name.strip())
    if m:
        return name[: m.start()].strip()
    return None


def extract(event_id: str) -> dict[str, Any]:
    event_dir = EVENTS / event_id
    manifest_path = event_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"No manifest for event '{event_id}'")

    manifest = json.loads(manifest_path.read_text())
    bbox: list[float] = manifest["bbox"]  # [west, south, east, north]
    bbox_geom = box(*bbox)

    # Build flood union from NRSC snapshot GeoJSONs
    flood_polys = []
    for snap in manifest.get("nrsc_snapshots", []):
        snap_path = event_dir / snap["path"]
        if snap_path.exists():
            fc = json.loads(snap_path.read_text())
            for f in fc.get("features", []):
                try:
                    flood_polys.append(shape(f["geometry"]))
                except Exception:
                    pass
    flood_union = unary_union(flood_polys) if flood_polys else None
    print(f"[extract-kseb] {event_id}")
    print(f"  Flood union: {len(flood_polys)} source polygons → {flood_union.geom_type if flood_union else 'None'}")

    features: list[dict] = []
    feeder_count = 0

    # ── Feeders ──────────────────────────────────────────────────────────────
    for filename, voltage in FEEDER_LAYERS:
        layer_path = KSEB_DIR / filename
        if not layer_path.exists():
            print(f"  WARN: {filename} not found, skipping")
            continue
        fc = json.loads(layer_path.read_text())
        role = VOLTAGE_ROLE[voltage]
        for feat in fc["features"]:
            try:
                geom = shape(feat["geometry"])
            except Exception:
                continue
            if not geom.intersects(bbox_geom):
                continue
            props = feat["properties"]
            feeder_code = props.get("Feeder") or props.get("Code") or "?"
            name = props.get("Name") or feeder_code
            asset_id = f"kseb_{voltage}kv_{_safe_name(feeder_code)}"

            # Flood intersection
            flood_exposed = False
            flood_overlap_m = 0.0
            if flood_union is not None:
                flood_exposed = geom.intersects(flood_union)

            eligible = role in ELIGIBLE_ROLES and flood_exposed
            features.append({
                "type": "Feature",
                "geometry": feat["geometry"],
                "properties": {
                    "asset_id": asset_id,
                    "asset_role": role,
                    "source": "kseb_pse",
                    "feeder_code": feeder_code,
                    "name": name,
                    "voltage_kv": int(voltage),
                    "length_km": props.get("Length_km"),
                    "owner": props.get("Owner"),
                    "status": props.get("Status"),
                    "scenario_eligible": eligible,
                    "flood_exposed": flood_exposed,
                    "corridor_group_id": None,
                    "exclusion_reason": None if eligible else (
                        "not_flood_exposed" if not flood_exposed else f"role_{role}"
                    ),
                },
            })
            feeder_count += 1

    # ── Substations ──────────────────────────────────────────────────────────
    sub_path = KSEB_DIR / "substations.geojson"
    sub_count = 0
    if sub_path.exists():
        fc = json.loads(sub_path.read_text())
        for feat in fc["features"]:
            try:
                geom = shape(feat["geometry"])
            except Exception:
                continue
            if not geom.intersects(bbox_geom):
                continue
            props = feat["properties"]
            code = props.get("Code") or "?"
            name = props.get("Location") or code
            voltage = str(props.get("Class") or "?")
            asset_id = f"kseb_sub_{_safe_name(code)}_{voltage}kv"
            flood_exposed = bool(flood_union and geom.intersects(flood_union))
            eligible = flood_exposed and props.get("Status") == "In Service"
            features.append({
                "type": "Feature",
                "geometry": feat["geometry"],
                "properties": {
                    "asset_id": asset_id,
                    "asset_role": "substation",
                    "source": "kseb_pse",
                    "code": code,
                    "name": name,
                    "voltage_kv": int(voltage) if voltage.isdigit() else None,
                    "owner": props.get("Owner"),
                    "status": props.get("Status"),
                    "sld_url": f"http://pse.kseb.in/PSEHome/resources/gridnew/sld/{code}{voltage}.pdf" if code != "?" else None,
                    "scenario_eligible": eligible,
                    "flood_exposed": flood_exposed,
                    "corridor_group_id": None,
                    "exclusion_reason": None if eligible else (
                        "not_flood_exposed" if not flood_exposed else "not_in_service"
                    ),
                },
            })
            sub_count += 1

    # ── Corridor detection via naming convention ──────────────────────────────
    # Real KSEB parallel circuits share source-destination but differ by suffix I / II / III
    # e.g. "Areakode -Keezhissery I" & "Areakode -Keezhissery II"
    eligible_feeders = [
        f for f in features
        if f["properties"].get("scenario_eligible")
        and f["properties"].get("asset_role") in ELIGIBLE_ROLES
    ]
    corridor_map: dict[str, list[dict]] = {}
    ungrouped: list[dict] = []
    for feat in eligible_feeders:
        base = _parse_corridor_base(feat["properties"]["name"])
        if base:
            corridor_map.setdefault(base, []).append(feat)
        else:
            ungrouped.append(feat)

    # Also try geometry-based pairing for feeders without naming convention
    # (same source-destination written differently): Hausdorff ≤ 500 m, length ratio ≥ 0.70
    from pyproj import Transformer
    from shapely.ops import transform as shp_transform
    to_m = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)

    def to_metric(geom):
        return shp_transform(to_m.transform, geom)

    ungrouped_metric = [(f, to_metric(shape(f["geometry"]))) for f in ungrouped]
    geo_groups: dict[str, list[dict]] = {}
    assigned: set[str] = set()
    for i, (left, left_m) in enumerate(ungrouped_metric):
        lid = left["properties"]["asset_id"]
        if lid in assigned:
            continue
        group: list[dict] = [left]
        for right, right_m in ungrouped_metric[i + 1:]:
            rid = right["properties"]["asset_id"]
            if rid in assigned:
                continue
            try:
                lr = min(left_m.length, right_m.length) / max(left_m.length, right_m.length)
                hd = left_m.hausdorff_distance(right_m)
                if lr >= 0.70 and hd <= 500.0:
                    group.append(right)
            except Exception:
                continue
        if len(group) > 1:
            base = left["properties"]["name"]
            geo_groups[base] = group
            assigned.update(f["properties"]["asset_id"] for f in group)

    corridor_map.update(geo_groups)

    group_no = 0
    corridor_groups: list[str] = []
    for base, members in corridor_map.items():
        if len(members) < 2:
            continue
        group_no += 1
        group_id = f"{event_id}_KSEB_CORRIDOR_{group_no}"
        corridor_groups.append(group_id)
        for feat in members:
            feat["properties"]["corridor_group_id"] = group_id
            feat["properties"]["corridor_base"] = base
        print(f"  Corridor {group_id}: {[m['properties']['name'] for m in members]}")

    has_corridor = group_no > 0
    eligible_features = [f for f in features if f["properties"].get("scenario_eligible")]

    print(f"  {feeder_count} feeders, {sub_count} substations in bbox")
    print(f"  {len(eligible_features)} flood-exposed eligible assets, {group_no} corridor groups")
    print(f"  → simulation_ready: {has_corridor}")

    # ── Build output ──────────────────────────────────────────────────────────
    collection: dict[str, Any] = {
        "type": "FeatureCollection",
        "metadata": {
            "event_id": event_id,
            "source": "kseb_pse_v3.2",
            "authority": "KSEB Power System Engineering wing — pse.kseb.in — version 3.2 as on 31/03/2026",
            "claim": "Real KSEB transmission topology; flood exposure from NRSC NDEM; not confirmed physical failure.",
            "crs": "EPSG:4326",
            "bbox": bbox,
            "kseb_assets": len(features),
        },
        "features": features,
    }

    bundle_path = event_dir / "exposure_bundle.geojson"
    bundle_path.write_text(json.dumps(collection, ensure_ascii=False, indent=2))

    summary: dict[str, Any] = {
        "event_id": event_id,
        "source": "kseb_pse",
        "assets_total": len(features),
        "roles": {},
        "exact_intersections": len([f for f in features if f["properties"].get("flood_exposed")]),
        "scenario_eligible_assets": len(eligible_features),
        "eligible_asset_ids": [f["properties"]["asset_id"] for f in eligible_features],
        "corridor_groups": corridor_groups,
        "simulation_ready": has_corridor,
        "kseb_feeders_in_bbox": feeder_count,
        "kseb_substations_in_bbox": sub_count,
    }
    for f in features:
        r = f["properties"].get("asset_role", "other")
        summary["roles"][r] = summary["roles"].get(r, 0) + 1

    (event_dir / "exposure_summary.json").write_text(json.dumps(summary, indent=2))
    manifest["simulation_ready"] = has_corridor
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))

    return summary


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--event-id", required=True)
    args = p.parse_args()
    summary = extract(args.event_id)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
