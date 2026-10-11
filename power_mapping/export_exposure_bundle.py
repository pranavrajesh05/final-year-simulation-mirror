#!/usr/bin/env python3
"""Create the compact, auditable GIS-to-simulation hand-off bundle.

This script deliberately separates *exposure* from *failure*.  It uses exact
geometry against the NRSC flood polygons; H3 is retained only as context.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as transform_geometry, unary_union


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "integration_data"
ASSETS = DATA / "electrical_assets_showcase.geojson"
FLOOD = DATA / "nrsc_flood_showcase.geojson"
H3_IMPACT = DATA / "h3_asset_impact.csv"
OUTPUT = DATA / "exposure_bundle.geojson"
SUMMARY = DATA / "exposure_summary.json"
SHOWCASE_METADATA = DATA / "showcase_metadata.json"
EVENT_ID = "KERALA_ELOOR_2026_08_09"


def _tags(props: dict) -> dict[str, str]:
    raw = str(props.get("other_tags") or "")
    return {k: v for k, v in re.findall(r'"([^"]+)"=>"([^"]*)"', raw)}


def normalize_role(props: dict, geometry_type: str) -> tuple[str, bool, str | None]:
    tags = _tags(props)
    tagged_power = tags.get("power")
    source_type = props.get("asset_type")
    dataset = str(props.get("source_dataset") or "")

    if tagged_power == "substation":
        return "substation", geometry_type in {"Point", "Polygon", "MultiPolygon"}, (
            None if geometry_type in {"Point", "Polygon", "MultiPolygon"}
            else "substation tag has non-area line geometry"
        )
    if tagged_power == "transformer":
        return "power_transformer", geometry_type == "Point", None
    if source_type == "transformer" or "REC_Transformers" in dataset:
        return "distribution_transformer", False, "town-level aggregate, not an individual transformer"
    if source_type == "substation":
        return "substation", True, None
    if source_type == "power_source":
        return "generator", True, None
    if source_type == "power_line":
        return "transmission_line", True, None
    return str(source_type or "unknown"), False, "unsupported asset role"


def load_h3() -> dict[str, dict[str, str]]:
    with H3_IMPACT.open(newline="") as handle:
        return {row["asset_id"]: row for row in csv.DictReader(handle)}


def main() -> int:
    assets = json.loads(ASSETS.read_text())["features"]
    flood_features = json.loads(FLOOD.read_text())["features"]
    flood = unary_union([shape(feature["geometry"]) for feature in flood_features])
    h3_rows = load_h3()
    to_m = Transformer.from_crs(4326, 32643, always_xy=True)
    flood_m = transform_geometry(to_m.transform, flood)

    prepared = []
    direct_lines = []
    for feature in assets:
        props = dict(feature.get("properties") or {})
        geom = shape(feature["geometry"])
        geom_m = transform_geometry(to_m.transform, geom)
        intersection = geom_m.intersection(flood_m)
        role, role_eligible, exclusion = normalize_role(props, geom.geom_type)
        exact = not intersection.is_empty
        total_length = float(geom_m.length) if "Line" in geom.geom_type else None
        flooded_length = float(intersection.length) if total_length is not None else None
        flooded_ratio = flooded_length / total_length if total_length and total_length > 0 else None
        distance = float(geom_m.distance(flood_m))
        asset_id = str(props["asset_id"])
        h3 = h3_rows.get(asset_id, {})
        evidence = "EXACT_GEOMETRY" if exact else (
            "H3_CONTEXT" if h3.get("intersecting_flood_h3_cells") else "NEARBY"
        )
        eligible = bool(role_eligible and exact and role in {
            "transmission_line", "power_transformer", "substation", "generator"
        })
        out_props = {
            **props,
            "event_id": EVENT_ID,
            "asset_role": role,
            "geometry_type": geom.geom_type,
            "exact_flood_intersection": exact,
            "flooded_length_m": round(flooded_length, 2) if flooded_length is not None else None,
            "asset_length_m": round(total_length, 2) if total_length is not None else None,
            "flooded_length_ratio": round(flooded_ratio, 6) if flooded_ratio is not None else None,
            "distance_to_flood_m": round(distance, 2),
            "h3_cell": h3.get("h3_cell"),
            "h3_flood_cells": h3.get("intersecting_flood_h3_cells") or "",
            "evidence_class": evidence,
            "scenario_eligible": eligible,
            "exclusion_reason": exclusion if not eligible else None,
            "corridor_group_id": None,
            "flood_source": "NRSC flood polygon 2026-08-09 18:00",
            "flood_depth_m": None,
        }
        item = {"type": "Feature", "geometry": mapping(geom), "properties": out_props}
        prepared.append(item)
        if eligible and role == "transmission_line":
            direct_lines.append((item, geom_m))

    # Detect colocated/parallel exposed corridors without hard-coding asset IDs.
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
            length_ratio = min(left_geom.length, right_geom.length) / max(left_geom.length, right_geom.length)
            if length_ratio >= 0.8 and left_geom.hausdorff_distance(right_geom) <= 150.0:
                group.append(right)
        if len(group) > 1:
            group_no += 1
            group_id = f"{EVENT_ID}_CORRIDOR_{group_no}"
            for item in group:
                item["properties"]["corridor_group_id"] = group_id
                assigned.add(item["properties"]["asset_id"])

    showcase = json.loads(SHOWCASE_METADATA.read_text()) if SHOWCASE_METADATA.exists() else {}
    collection = {
        "type": "FeatureCollection",
        "metadata": {
            "event_id": EVENT_ID,
            "authority": "Exact geometry is authoritative; H3 is context only.",
            "claim": "Exposure evidence, not confirmed physical failure.",
            "crs": "EPSG:4326",
            "bbox": showcase.get("bbox"),
            "observation_dates": showcase.get("dates"),
        },
        "features": prepared,
    }
    OUTPUT.write_text(json.dumps(collection, indent=2) + "\n")

    eligible = [f for f in prepared if f["properties"]["scenario_eligible"]]
    summary = {
        "event_id": EVENT_ID,
        "assets_total": len(prepared),
        "roles": dict(Counter(f["properties"]["asset_role"] for f in prepared)),
        "exact_intersections": sum(f["properties"]["exact_flood_intersection"] for f in prepared),
        "scenario_eligible_assets": len(eligible),
        "eligible_asset_ids": [f["properties"]["asset_id"] for f in eligible],
        "corridor_groups": sorted({
            f["properties"]["corridor_group_id"] for f in eligible
            if f["properties"]["corridor_group_id"]
        }),
        "direct_power_transformers": sum(
            f["properties"]["scenario_eligible"] and f["properties"]["asset_role"] == "power_transformer"
            for f in prepared
        ),
        "notes": [
            "Flood depth is unavailable and is never inferred from polygon intersection.",
            "Bharatmaps REC transformer rows are town-level aggregates and are excluded from component failure mapping.",
        ],
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
