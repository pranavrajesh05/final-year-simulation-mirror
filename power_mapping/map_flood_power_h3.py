#!/usr/bin/env python3
"""Map segmented flood pixels to H3 cells and nearby electrical infrastructure."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any, Iterable

import h3
import numpy as np
from PIL import Image, ImageDraw
from pyproj import Transformer
import rasterio
from rasterio.features import rasterize
from rasterio.transform import rowcol, xy
from shapely.geometry import Point, box, mapping, shape
from shapely.ops import transform as transform_geometry
from shapely.strtree import STRtree


ASSET_TYPES = ("transformer", "substation", "power_source", "power_line", "tower")


@dataclass
class Asset:
    asset_id: str
    asset_type: str
    dataset: str
    geometry: Any
    projected: Any
    properties: dict[str, Any]
    h3_cells: set[str]
    flood_overlap_pixels: int = 0
    nearest_flood_pixel_m: float | None = None


def parse_args() -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent
    project_dir = script_dir.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raster", type=Path, default=project_dir / "imagery/post_flood_20260810.tif")
    parser.add_argument("--mask", type=Path, default=project_dir / "process-satellite/flood_VH_mask.png")
    parser.add_argument("--regions", type=Path, default=project_dir / "process-satellite/flood_VH_regions.csv")
    parser.add_argument("--power-data", type=Path, default=script_dir / "data/raw")
    parser.add_argument("--output-dir", type=Path, default=script_dir / "output")
    parser.add_argument("--h3-resolution", type=int, default=12, choices=range(0, 16))
    parser.add_argument("--search-buffer-km", type=float, default=5.0)
    parser.add_argument("--nearby-metres", type=float, default=100.0)
    return parser.parse_args()


def classify_dataset(path: Path) -> str:
    name = path.name.lower()
    if "transformer" in name:
        return "transformer"
    if "sub_station" in name or "substation" in name or "sub_stations" in name:
        return "substation"
    if "tower" in name or "pylon" in name:
        return "tower"
    if "line" in name:
        return "power_line"
    return "power_source"


def serializable_properties(properties: dict[str, Any]) -> dict[str, Any]:
    result = {}
    for key, value in properties.items():
        if value is None or isinstance(value, (str, int, float, bool)):
            result[str(key)] = value
        else:
            result[str(key)] = str(value)
    return result


def iter_geojsonl(path: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                yield line_number, json.loads(line)
            except json.JSONDecodeError:
                continue


def connected_regions(mask: np.ndarray) -> tuple[np.ndarray, list[int]]:
    """Label 8-connected regions in top-to-bottom scan order."""
    height, width = mask.shape
    labels = np.zeros(mask.shape, dtype=np.int32)
    sizes: list[int] = []
    region_id = 0
    for start_row, start_col in zip(*np.nonzero(mask)):
        if labels[start_row, start_col]:
            continue
        region_id += 1
        labels[start_row, start_col] = region_id
        queue = deque([(int(start_row), int(start_col))])
        size = 0
        while queue:
            current_row, current_col = queue.popleft()
            size += 1
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    nr, nc = current_row + dr, current_col + dc
                    if 0 <= nr < height and 0 <= nc < width and mask[nr, nc] and not labels[nr, nc]:
                        labels[nr, nc] = region_id
                        queue.append((nr, nc))
        sizes.append(size)
    return labels, sizes


def read_region_scores(path: Path, component_sizes: list[int]) -> tuple[dict[int, float], list[dict[str, str]]]:
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    csv_sizes = [int(row["area_px"]) for row in rows]
    if csv_sizes != component_sizes:
        raise ValueError(
            "Mask components do not match flood_VH_regions.csv. "
            f"mask={component_sizes}, csv={csv_sizes}"
        )
    return {int(row["id"]): float(row["mean_score"]) for row in rows}, rows


def sampled_h3_cells(projected: Any, to_wgs84: Transformer, resolution: int) -> set[str]:
    if projected.is_empty:
        return set()
    if projected.geom_type == "Point":
        points = [projected]
    elif projected.geom_type in {"LineString", "LinearRing"}:
        step = max(5.0, h3.average_hexagon_edge_length(resolution, unit="m") / 2)
        count = max(1, math.ceil(projected.length / step))
        points = [projected.interpolate(i / count, normalized=True) for i in range(count + 1)]
    elif projected.geom_type.startswith("Multi") or projected.geom_type == "GeometryCollection":
        cells: set[str] = set()
        for part in projected.geoms:
            cells.update(sampled_h3_cells(part, to_wgs84, resolution))
        return cells
    else:
        points = [projected.representative_point()]
    cells = set()
    for point in points:
        lon, lat = to_wgs84.transform(point.x, point.y)
        cells.add(h3.latlng_to_cell(lat, lon, resolution))
    return cells


def load_assets(
    data_dir: Path,
    search_polygon_wgs84: Any,
    to_projected: Transformer,
    to_wgs84: Transformer,
    h3_resolution: int,
) -> tuple[list[Asset], dict[str, dict[str, int]]]:
    assets: list[Asset] = []
    stats: dict[str, dict[str, int]] = {}
    paths = sorted(path for path in data_dir.rglob("*.geojsonl") if path.is_file())
    if not paths:
        raise FileNotFoundError(f"No extracted .geojsonl files found below {data_dir}")
    for path in paths:
        asset_type = classify_dataset(path)
        scanned = selected = invalid = 0
        for line_number, feature in iter_geojsonl(path):
            scanned += 1
            try:
                geometry = shape(feature.get("geometry"))
                if not geometry.is_valid:
                    geometry = geometry.buffer(0)
            except Exception:
                invalid += 1
                continue
            if geometry.is_empty or not search_polygon_wgs84.intersects(geometry):
                continue
            selected += 1
            projected = transform_geometry(to_projected.transform, geometry)
            dataset = path.name
            source_id = feature.get("id") or feature.get("properties", {}).get("objectid") or line_number
            asset_id = f"{dataset}:{source_id}"
            assets.append(
                Asset(
                    asset_id=asset_id,
                    asset_type=asset_type,
                    dataset=dataset,
                    geometry=geometry,
                    projected=projected,
                    properties=serializable_properties(feature.get("properties") or {}),
                    h3_cells=sampled_h3_cells(projected, to_wgs84, h3_resolution),
                )
            )
        stats[path.name] = {"scanned": scanned, "selected": selected, "invalid": invalid}
        print(f"{path.name}: selected {selected} of {scanned}")
    return assets, stats


def exact_flood_exposure(
    assets: list[Asset],
    flood_mask: np.ndarray,
    raster_transform: Any,
    flood_tree: STRtree,
) -> None:
    raster_shape = flood_mask.shape
    for asset in assets:
        burned = rasterize(
            [(mapping(asset.geometry), 1)],
            out_shape=raster_shape,
            transform=raster_transform,
            fill=0,
            all_touched=True,
            dtype="uint8",
        )
        asset.flood_overlap_pixels = int(np.count_nonzero((burned > 0) & flood_mask))
        nearest_index = int(flood_tree.nearest(asset.projected))
        asset.nearest_flood_pixel_m = float(asset.projected.distance(flood_tree.geometries[nearest_index]))


def output_assets(path: Path, assets: list[Asset]) -> None:
    features = []
    for asset in assets:
        properties = {
            "asset_id": asset.asset_id,
            "asset_type": asset.asset_type,
            "source_dataset": asset.dataset,
            "h3_cells": sorted(asset.h3_cells),
            "flood_overlap_pixels": asset.flood_overlap_pixels,
            "nearest_flood_pixel_m": round(asset.nearest_flood_pixel_m or 0.0, 2),
            **asset.properties,
        }
        features.append({"type": "Feature", "geometry": mapping(asset.geometry), "properties": properties})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}) + "\n")


def map_h3_cells(
    flood_cells: set[str],
    assets: list[Asset],
    to_projected: Transformer,
    nearby_metres: float,
) -> dict[str, dict[str, Any]]:
    assets_by_type = {asset_type: [a for a in assets if a.asset_type == asset_type] for asset_type in ASSET_TYPES}
    trees = {
        asset_type: STRtree([asset.projected for asset in typed_assets])
        for asset_type, typed_assets in assets_by_type.items()
        if typed_assets
    }
    h3_assets: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for asset in assets:
        for cell in asset.h3_cells:
            h3_assets[cell][asset.asset_type].add(asset.asset_id)

    result: dict[str, dict[str, Any]] = {}
    for index, cell in enumerate(sorted(flood_cells), start=1):
        lat, lon = h3.cell_to_latlng(cell)
        east, north = to_projected.transform(lon, lat)
        point = Point(east, north)
        row: dict[str, Any] = {"h3_cell": cell, "h3_center_lon": lon, "h3_center_lat": lat}
        for asset_type in ASSET_TYPES:
            same_ids = sorted(h3_assets[cell][asset_type])
            row[f"same_h3_{asset_type}_count"] = len(same_ids)
            row[f"same_h3_{asset_type}_ids"] = "|".join(same_ids)
            typed_assets = assets_by_type[asset_type]
            tree = trees.get(asset_type)
            if not tree:
                row[f"nearby_{asset_type}_count"] = 0
                row[f"nearest_{asset_type}_m"] = ""
                row[f"nearest_{asset_type}_id"] = ""
                continue
            nearby_indices = tree.query(point.buffer(nearby_metres), predicate="intersects")
            nearest_index = int(tree.nearest(point))
            row[f"nearby_{asset_type}_count"] = len(nearby_indices)
            row[f"nearest_{asset_type}_m"] = round(point.distance(tree.geometries[nearest_index]), 2)
            row[f"nearest_{asset_type}_id"] = typed_assets[nearest_index].asset_id
        result[cell] = row
        if index % 5000 == 0:
            print(f"Mapped {index}/{len(flood_cells)} H3 flood cells")
    return result


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def draw_overlay(base_path: Path, output_path: Path, flood_mask: np.ndarray, assets: list[Asset], transform: Any) -> None:
    base = Image.open(base_path).convert("RGB")
    pixels = np.asarray(base).copy()
    tint = np.array([0, 210, 255], dtype=np.uint8)
    pixels[flood_mask] = (pixels[flood_mask].astype(np.uint16) * 2 // 5 + tint.astype(np.uint16) * 3 // 5).astype(np.uint8)
    image = Image.fromarray(pixels)
    draw = ImageDraw.Draw(image)
    colors = {"transformer": "#ff3b30", "substation": "#ffd60a", "power_source": "#34c759", "power_line": "#ff9500", "tower": "#af52de"}

    def pixel_point(coordinate: tuple[float, float]) -> tuple[int, int]:
        row, col = rowcol(transform, coordinate[0], coordinate[1])
        return int(col), int(row)

    def draw_geometry(geometry: Any, color: str) -> None:
        if geometry.geom_type == "Point":
            col, row = pixel_point((geometry.x, geometry.y))
            draw.ellipse((col - 5, row - 5, col + 5, row + 5), fill=color, outline="white", width=1)
        elif geometry.geom_type in {"LineString", "LinearRing"}:
            points = [pixel_point(tuple(coord[:2])) for coord in geometry.coords]
            if len(points) > 1:
                draw.line(points, fill=color, width=3)
        elif geometry.geom_type == "Polygon":
            points = [pixel_point(tuple(coord[:2])) for coord in geometry.exterior.coords]
            draw.line(points, fill=color, width=3)
        elif hasattr(geometry, "geoms"):
            for part in geometry.geoms:
                draw_geometry(part, color)

    for asset in assets:
        draw_geometry(asset.geometry, colors[asset.asset_type])
    image.save(output_path)


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    flood_mask = np.asarray(Image.open(args.mask).convert("L")) > 0

    with rasterio.open(args.raster) as raster:
        if raster.crs.to_epsg() != 4326:
            raise ValueError(f"Expected EPSG:4326 raster, found {raster.crs}")
        if flood_mask.shape != (raster.height, raster.width):
            raise ValueError(f"Mask shape {flood_mask.shape} does not match raster {(raster.height, raster.width)}")
        raster_transform = raster.transform
        raster_bounds = raster.bounds

    labels, component_sizes = connected_regions(flood_mask)
    scores, region_rows = read_region_scores(args.regions, component_sizes)
    pixel_rows, pixel_cols = np.nonzero(flood_mask)
    lons, lats = xy(raster_transform, pixel_rows, pixel_cols, offset="center")
    h3_cells = [h3.latlng_to_cell(float(lat), float(lon), args.h3_resolution) for lon, lat in zip(lons, lats)]

    to_projected = Transformer.from_crs(4326, 32643, always_xy=True)
    to_wgs84 = Transformer.from_crs(32643, 4326, always_xy=True)
    aoi_wgs84 = box(*raster_bounds)
    aoi_projected = transform_geometry(to_projected.transform, aoi_wgs84)
    search_projected = aoi_projected.buffer(args.search_buffer_km * 1000)
    search_wgs84 = transform_geometry(to_wgs84.transform, search_projected)

    assets, source_stats = load_assets(
        args.power_data, search_wgs84, to_projected, to_wgs84, args.h3_resolution
    )
    flood_points_projected = [Point(*to_projected.transform(lon, lat)) for lon, lat in zip(lons, lats)]
    flood_tree = STRtree(flood_points_projected)
    exact_flood_exposure(assets, flood_mask, raster_transform, flood_tree)
    h3_mapping = map_h3_cells(set(h3_cells), assets, to_projected, args.nearby_metres)

    h3_fields = list(next(iter(h3_mapping.values())).keys())
    cell_pixel_count = Counter(h3_cells)
    cell_region_ids: dict[str, set[int]] = defaultdict(set)
    for row, col, cell in zip(pixel_rows, pixel_cols, h3_cells):
        cell_region_ids[cell].add(int(labels[row, col]))
    h3_rows = []
    for cell, mapped in h3_mapping.items():
        h3_rows.append({**mapped, "flood_pixel_count": cell_pixel_count[cell], "region_ids": "|".join(map(str, sorted(cell_region_ids[cell])))})
    write_csv(args.output_dir / "h3_flood_power_summary.csv", h3_rows, h3_fields + ["flood_pixel_count", "region_ids"])

    pixel_fieldnames = ["row", "col", "lon", "lat", "region_id", "mean_score", "h3_cell"] + [
        field for field in h3_fields if field not in {"h3_cell", "h3_center_lon", "h3_center_lat"}
    ]
    def iter_pixel_rows() -> Iterable[dict[str, Any]]:
        for row, col, lon, lat, cell in zip(pixel_rows, pixel_cols, lons, lats, h3_cells):
            region_id = int(labels[row, col])
            mapped = h3_mapping[cell]
            yield {
                "row": int(row), "col": int(col), "lon": lon, "lat": lat,
                "region_id": region_id, "mean_score": scores[region_id], "h3_cell": cell,
                **mapped,
            }
    write_csv(args.output_dir / "flood_pixels_power_h3.csv", iter_pixel_rows(), pixel_fieldnames)

    exposure_rows = []
    for asset in assets:
        representative = asset.geometry.representative_point()
        exposure_rows.append({
            "asset_id": asset.asset_id,
            "asset_type": asset.asset_type,
            "source_dataset": asset.dataset,
            "representative_lon": representative.x,
            "representative_lat": representative.y,
            "h3_cells": "|".join(sorted(asset.h3_cells)),
            "flood_overlap_pixels": asset.flood_overlap_pixels,
            "nearest_flood_pixel_m": round(asset.nearest_flood_pixel_m or 0.0, 2),
        })
    exposure_fields = ["asset_id", "asset_type", "source_dataset", "representative_lon", "representative_lat", "h3_cells", "flood_overlap_pixels", "nearest_flood_pixel_m"]
    write_csv(args.output_dir / "electrical_assets_flood_exposure.csv", exposure_rows, exposure_fields)
    output_assets(args.output_dir / "electrical_assets_aoi_buffer.geojson", assets)

    region_summary = defaultdict(lambda: Counter())
    for pixel in iter_pixel_rows():
        region = region_summary[pixel["region_id"]]
        for asset_type in ASSET_TYPES:
            region[f"pixels_near_{asset_type}"] += int(pixel[f"nearby_{asset_type}_count"] > 0)
    enriched_regions = []
    for source in region_rows:
        region_id = int(source["id"])
        centroid_lon, centroid_lat = xy(raster_transform, float(source["centroid_y"]), float(source["centroid_x"]), offset="center")
        enriched_regions.append({
            **source,
            "centroid_lon": centroid_lon,
            "centroid_lat": centroid_lat,
            "centroid_h3": h3.latlng_to_cell(centroid_lat, centroid_lon, args.h3_resolution),
            **region_summary[region_id],
        })
    region_fields = list(enriched_regions[0].keys())
    for asset_type in ASSET_TYPES:
        field = f"pixels_near_{asset_type}"
        if field not in region_fields:
            region_fields.append(field)
    write_csv(args.output_dir / "flood_regions_power_summary.csv", enriched_regions, region_fields)

    draw_overlay(args.mask, args.output_dir / "flood_power_overlay.png", flood_mask, assets, raster_transform)
    summary = {
        "raster_bounds": list(raster_bounds),
        "flood_pixels": int(flood_mask.sum()),
        "flood_regions": len(component_sizes),
        "h3_resolution": args.h3_resolution,
        "h3_flood_cells": len(set(h3_cells)),
        "search_buffer_km": args.search_buffer_km,
        "nearby_metres": args.nearby_metres,
        "assets_selected": len(assets),
        "assets_by_type": Counter(asset.asset_type for asset in assets),
        "assets_with_exact_flood_overlap": sum(asset.flood_overlap_pixels > 0 for asset in assets),
        "source_stats": source_stats,
    }
    summary["assets_by_type"] = dict(summary["assets_by_type"])
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
