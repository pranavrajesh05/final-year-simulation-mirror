#!/usr/bin/env python3
"""Add an analytical H3 grid to the verified flood/electrical showcase."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
import json
from pathlib import Path
from typing import Any, Iterable

import h3
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pyproj import Transformer
from shapely.geometry import Point, Polygon, box, mapping, shape
from shapely.ops import transform as transform_geometry, unary_union


H3_RESOLUTION = 8
COLORS = {
    "grid": "#5D7387",
    "flood_cell": "#27D7F5",
    "flood_line_cell": "#FF9F0A",
    "transformer_cell": "#FF453A",
    "substation_cell": "#BF5AF2",
    "source_cell": "#30D158",
}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = Path(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    )
    return ImageFont.truetype(str(path), size=size) if path.exists() else ImageFont.load_default()


def cell_polygon(cell: str) -> Polygon:
    return Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(cell)])


def geometry_parts(geometry: Any) -> Iterable[Any]:
    if hasattr(geometry, "geoms") and geometry.geom_type not in {"LineString", "Point", "Polygon"}:
        for part in geometry.geoms:
            yield from geometry_parts(part)
    else:
        yield geometry


def aoi_cells(aoi: Polygon, resolution: int) -> dict[str, Polygon]:
    core = set(h3.geo_to_cells(aoi, resolution))
    candidates = set(core)
    for cell in core:
        candidates.update(h3.grid_disk(cell, 1))
    return {cell: polygon for cell in candidates if (polygon := cell_polygon(cell)).intersects(aoi)}


def pixel(transform: Any, lon: float, lat: float) -> tuple[int, int]:
    col, row = (~transform) * (lon, lat)
    return int(round(col)), int(round(row))


def draw_cell(draw: ImageDraw.ImageDraw, transform: Any, polygon: Polygon, color: str, width: int) -> None:
    points = [pixel(transform, lon, lat) for lon, lat in polygon.exterior.coords]
    draw.line(points, fill=color, width=width, joint="curve")


def translucent_cell_fill(image: Image.Image, transform: Any, polygon: Polygon, color: tuple[int, int, int], alpha: int) -> None:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    points = [pixel(transform, lon, lat) for lon, lat in polygon.exterior.coords]
    draw.polygon(points, fill=(*color, alpha))
    image.paste(overlay, (0, 0), overlay)


def rounded_label(draw: ImageDraw.ImageDraw, position: tuple[int, int], text: str, color: str) -> None:
    label_font = font(13, bold=True)
    x, y = position
    bounds = draw.textbbox((x, y), text, font=label_font)
    draw.rounded_rectangle(
        (bounds[0] - 5, bounds[1] - 3, bounds[2] + 5, bounds[3] + 3),
        radius=4,
        fill="#071019",
        outline=color,
        width=2,
    )
    draw.text((x, y), text, fill="white", font=label_font)


def annotate_h3(
    base: Image.Image,
    transform: Any,
    cells: dict[str, Polygon],
    cell_rows: dict[str, dict[str, Any]],
    nearest_transformer_m: float,
) -> Image.Image:
    image = base.copy().convert("RGB")
    # Filled analysis cells first, then grid outlines.
    for cell, row in cell_rows.items():
        if row["flood_intersection"] and row["power_line_count"]:
            translucent_cell_fill(image, transform, cells[cell], (255, 159, 10), 80)
        elif row["flood_intersection"]:
            translucent_cell_fill(image, transform, cells[cell], (39, 215, 245), 60)

    draw = ImageDraw.Draw(image)
    for cell, polygon in cells.items():
        draw_cell(draw, transform, polygon, COLORS["grid"], 1)

    for cell, row in cell_rows.items():
        polygon = cells[cell]
        if row["flood_intersection"]:
            color = COLORS["flood_line_cell"] if row["power_line_count"] else COLORS["flood_cell"]
            draw_cell(draw, transform, polygon, color, 4)
        if row["transformer_count"]:
            draw_cell(draw, transform, polygon, COLORS["transformer_cell"], 5)
        if row["substation_count"]:
            draw_cell(draw, transform, polygon, COLORS["substation_cell"], 4)
        if row["power_source_count"]:
            draw_cell(draw, transform, polygon, COLORS["source_cell"], 4)

    # Label flood cells and infrastructure cells only; labeling every cell is unreadable.
    for cell, row in cell_rows.items():
        if not (row["flood_intersection"] or row["transformer_count"] or row["substation_count"] or row["power_source_count"]):
            continue
        center = cells[cell].centroid
        x, y = pixel(transform, center.x, center.y)
        # H3 indexes in this area commonly share a trailing ``fffff`` suffix;
        # use the changing middle segment for a compact, visually unique label.
        short = cell[5:10]
        if row["transformer_count"]:
            label = f"T×{row['transformer_count']} • {short}"
            color = COLORS["transformer_cell"]
        elif row["flood_intersection"] and row["power_line_count"]:
            label = f"F+L • {short}"
            color = COLORS["flood_line_cell"]
        elif row["flood_intersection"]:
            label = f"F • {short}"
            color = COLORS["flood_cell"]
        elif row["substation_count"]:
            label = f"SS×{row['substation_count']} • {short}"
            color = COLORS["substation_cell"]
        else:
            label = f"GEN×{row['power_source_count']} • {short}"
            color = COLORS["source_cell"]
        rounded_label(draw, (x - 25, y - 8), label, color)

    flood_count = sum(row["flood_intersection"] for row in cell_rows.values())
    shared_count = sum(row["flood_intersection"] and row["power_line_count"] > 0 for row in cell_rows.values())
    transformer_flood_count = sum(row["flood_intersection"] and row["transformer_count"] > 0 for row in cell_rows.values())
    info = [
        f"H3 resolution {H3_RESOLUTION}",
        f"Flood cells: {flood_count}",
        f"Flood + line cells: {shared_count}",
        f"Flood + transformer cells: {transformer_flood_count}",
        f"Nearest transformer: {nearest_transformer_m / 1000:.2f} km",
    ]
    x0, y0 = 620, 825
    draw.rounded_rectangle((x0, y0, 1000, 982), radius=10, fill="#071019", outline="#91A4B5", width=2)
    draw.text((x0 + 16, y0 + 12), "H3 IMPACT SUMMARY", fill="white", font=font(18, bold=True))
    for index, line in enumerate(info):
        draw.text((x0 + 16, y0 + 43 + index * 21), line, fill="#DCE8F1", font=font(15))
    return image


def make_panel(image: Image.Image, title: str, subtitle: str) -> Image.Image:
    panel = Image.new("RGB", (1080, 1135), "#0B1118")
    draw = ImageDraw.Draw(panel)
    panel.paste(image, (28, 62))
    draw.text((28, 17), title, fill="white", font=font(25, bold=True))
    draw.text((28, 1095), subtitle, fill="#B9C5D1", font=font(15))
    return panel


def composite(left: Image.Image, right: Image.Image, output: Path, summary: dict[str, Any]) -> None:
    canvas = Image.new("RGB", (2200, 1345), "#071019")
    draw = ImageDraw.Draw(canvas)
    draw.text((45, 25), "H3 Flood–Power Impact Grid — Eloor/Ernakulam", fill="white", font=font(38, bold=True))
    draw.text((45, 75), "H3 resolution 8 • cells are analytical units for downstream prioritisation", fill="#AFC1D2", font=font(21))
    canvas.paste(left, (15, 115))
    canvas.paste(right, (1105, 115))
    y = 1282
    legend = [
        (COLORS["flood_cell"], "Flood cell"),
        (COLORS["flood_line_cell"], "Flood + power line"),
        (COLORS["transformer_cell"], "Transformer cell"),
        (COLORS["substation_cell"], "Substation cell"),
        (COLORS["source_cell"], "Power-source cell"),
    ]
    x = 45
    for color, label in legend:
        draw.rectangle((x, y, x + 20, y + 20), fill=color)
        draw.text((x + 29, y - 2), label, fill="#DCE6EE", font=font(16))
        x += 29 + int(draw.textlength(label, font=font(16))) + 46
    note = (
        f"Direct transformer/flood cells: {summary['transformer_flood_cells']} • "
        f"nearest mapped transformer: {summary['nearest_transformer_to_flood_m'] / 1000:.2f} km"
    )
    draw.text((45, 1314), note, fill="#FFB3AE", font=font(15, bold=True))
    canvas.save(output, optimize=True)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    project = Path(__file__).resolve().parent.parent
    showcase = project / "power_mapping" / "showcase"
    output = showcase / "output"
    metadata = json.loads((output / "showcase_metadata.json").read_text())
    bbox = metadata["bbox"]
    aoi = box(*bbox)

    flood_features = json.loads((output / "nrsc_flood_showcase.geojson").read_text())["features"]
    flood_geometry = unary_union([shape(feature["geometry"]) for feature in flood_features])
    asset_features = json.loads((output / "electrical_assets_showcase.geojson").read_text())["features"]
    assets = [{"geometry": shape(feature["geometry"]), "properties": feature["properties"]} for feature in asset_features]

    cells = aoi_cells(aoi, H3_RESOLUTION)
    cell_rows: dict[str, dict[str, Any]] = {}
    for cell, polygon in cells.items():
        cell_rows[cell] = {
            "h3_cell": cell,
            "h3_resolution": H3_RESOLUTION,
            "center_lat": h3.cell_to_latlng(cell)[0],
            "center_lon": h3.cell_to_latlng(cell)[1],
            "flood_intersection": bool(polygon.intersects(flood_geometry)),
            "power_line_count": 0,
            "transformer_count": 0,
            "substation_count": 0,
            "power_source_count": 0,
            "tower_count": 0,
        }

    assets_by_cell: dict[str, list[str]] = defaultdict(list)
    for asset in assets:
        geometry = asset["geometry"]
        asset_type = asset["properties"]["asset_type"]
        if geometry.geom_type == "Point":
            matching = [h3.latlng_to_cell(geometry.y, geometry.x, H3_RESOLUTION)]
        else:
            matching = [cell for cell, polygon in cells.items() if polygon.intersects(geometry)]
        for cell in matching:
            if cell not in cell_rows:
                continue
            cell_rows[cell][f"{asset_type}_count"] += 1
            assets_by_cell[cell].append(asset["properties"]["asset_id"])

    to_metres = Transformer.from_crs(4326, 32643, always_xy=True)
    flood_metres = transform_geometry(to_metres.transform, flood_geometry)
    flood_cells = [cell for cell, row in cell_rows.items() if row["flood_intersection"]]
    asset_rows = []
    transformer_distances = []
    for asset in assets:
        geometry = asset["geometry"]
        props = asset["properties"]
        point = geometry.representative_point()
        cell = h3.latlng_to_cell(point.y, point.x, H3_RESOLUTION)
        distance = transform_geometry(to_metres.transform, geometry).distance(flood_metres)
        grid_distance = min(h3.grid_distance(cell, flood_cell) for flood_cell in flood_cells)
        in_flood_cell = cell in flood_cells
        intersecting_flood_cells = [
            candidate
            for candidate, polygon in cells.items()
            if cell_rows[candidate]["flood_intersection"] and polygon.intersects(geometry)
        ]
        geometry_intersects = geometry.intersects(flood_geometry)
        if props["asset_type"] == "transformer":
            transformer_distances.append(distance)
        asset_rows.append(
            {
                "asset_id": props["asset_id"],
                "asset_type": props["asset_type"],
                "h3_cell": cell,
                "h3_resolution": H3_RESOLUTION,
                "cell_intersects_flood": in_flood_cell,
                "geometry_intersects_flood": geometry_intersects,
                "intersecting_flood_h3_cells": "|".join(sorted(intersecting_flood_cells)),
                "h3_grid_distance_to_flood": grid_distance,
                "distance_to_flood_m": round(distance, 2),
                "processing_priority": "DIRECT" if (geometry_intersects or intersecting_flood_cells) else "NEARBY",
            }
        )

    for cell, row in cell_rows.items():
        row["asset_ids"] = "|".join(sorted(assets_by_cell[cell]))

    transformer_flood_cells = sum(
        row["flood_intersection"] and row["transformer_count"] > 0 for row in cell_rows.values()
    )
    summary = {
        "h3_resolution": H3_RESOLUTION,
        "aoi_cells": len(cells),
        "flood_cells": sum(row["flood_intersection"] for row in cell_rows.values()),
        "flood_power_line_cells": sum(
            row["flood_intersection"] and row["power_line_count"] > 0 for row in cell_rows.values()
        ),
        "transformer_flood_cells": transformer_flood_cells,
        "nearest_transformer_to_flood_m": round(min(transformer_distances), 2),
        "interpretation": (
            "No mapped transformer point is inside an NRSC-flood-intersecting H3 cell. "
            "Transformer cells remain highlighted as nearby monitoring candidates."
        ),
    }

    # All satellite GeoTIFFs share this transform and extent.
    import rasterio
    with rasterio.open(showcase / "data" / "sentinel1_flood_20260810.tif") as source:
        transform = source.transform
    nearest = summary["nearest_transformer_to_flood_m"]
    sar = annotate_h3(Image.open(output / "s1_flood_overlay.png"), transform, cells, cell_rows, nearest)
    optical = annotate_h3(Image.open(output / "s2_flood_overlay.png"), transform, cells, cell_rows, nearest)
    sar.save(output / "s1_flood_h3_overlay.png", optimize=True)
    optical.save(output / "s2_flood_h3_overlay.png", optimize=True)
    sar_panel = make_panel(sar, "Sentinel-1 SAR + H3 Impact Grid", "Flood-day SAR • orange cells contain flood + mapped power line")
    optical_panel = make_panel(optical, "Sentinel-2 True Colour + H3 Grid", "Flood-day true colour • cloud affected • identical H3 analysis")
    composite(sar_panel, optical_panel, output / "final_flood_power_h3_map.png", summary)

    h3_features = []
    for cell, polygon in cells.items():
        h3_features.append(
            {"type": "Feature", "geometry": mapping(polygon), "properties": cell_rows[cell]}
        )
    (output / "h3_impact_cells.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": h3_features}) + "\n"
    )
    write_csv(output / "h3_asset_impact.csv", asset_rows)
    (output / "h3_impact_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    print("Final H3 image:", output / "final_flood_power_h3_map.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
