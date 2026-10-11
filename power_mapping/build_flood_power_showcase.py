#!/usr/bin/env python3
"""Build a presentation-ready Kerala flood/electrical-infrastructure showcase."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import shutil
from typing import Any, Iterable

from dotenv import load_dotenv
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_bounds
import requests
from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union


CENTER_LAT = 10.068
CENTER_LON = 76.323
RADIUS_KM = 7.5
WIDTH = 1024
HEIGHT = 1024

S1_PRE_DATE = "2026-07-29"
S1_FLOOD_DATE = "2026-08-10"
S2_PRE_DATE = "2026-07-24"
S2_FLOOD_DATE = "2026-08-10"

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"

S1_EVALSCRIPT = """
//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "VH", "dataMask"]}],
          output: {bands: 3, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) { return [s.VV, s.VH, s.dataMask]; }
"""

S2_EVALSCRIPT = """
//VERSION=3
function setup() {
  return {input: [{bands: ["B04", "B03", "B02", "SCL", "dataMask"],
                   units: ["REFLECTANCE", "REFLECTANCE", "REFLECTANCE", "DN", "DN"]}],
          output: {bands: 5, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) { return [s.B04, s.B03, s.B02, s.SCL, s.dataMask]; }
"""

COLORS = {
    "flood": "#35D6FF",
    "power_line": "#FF9F0A",
    "transformer": "#FF453A",
    "substation": "#BF5AF2",
    "power_source": "#30D158",
    "tower": "#FFD60A",
}


def parse_args() -> argparse.Namespace:
    project = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", type=Path, default=project)
    parser.add_argument("--force-download", action="store_true")
    parser.add_argument(
        "--cleanup-national-power-cache",
        action="store_true",
        help="After a successful build, delete the reproducible national release cache.",
    )
    return parser.parse_args()


def bbox_for_radius(lat: float, lon: float, radius_km: float) -> list[float]:
    lat_offset = radius_km / 111.32
    lon_offset = radius_km / (111.32 * math.cos(math.radians(lat)))
    return [lon - lon_offset, lat - lat_offset, lon + lon_offset, lat + lat_offset]


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for name in names:
        if Path(name).exists():
            return ImageFont.truetype(name, size=size)
    return ImageFont.load_default()


def get_token(client_id: str, client_secret: str) -> str:
    response = requests.post(
        TOKEN_URL,
        data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret},
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def download_product(
    token: str,
    collection: str,
    date: str,
    bbox: list[float],
    output: Path,
    evalscript: str,
    force: bool,
) -> None:
    if output.exists() and not force:
        print(f"Using cached {output.name} ({output.stat().st_size / 1048576:.1f} MiB)")
        return
    data_filter: dict[str, Any] = {
        "timeRange": {"from": f"{date}T00:00:00Z", "to": f"{date}T23:59:59Z"},
    }
    processing: dict[str, Any] = {}
    if collection == "sentinel-1-grd":
        data_filter.update({"acquisitionMode": "IW", "polarization": "DV"})
        processing.update({"orthorectify": True, "backCoeff": "GAMMA0_TERRAIN"})
    else:
        data_filter.update({"maxCloudCoverage": 100, "mosaickingOrder": "mostRecent"})
    payload = {
        "input": {
            "bounds": {"bbox": bbox, "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
            "data": [{"type": collection, "dataFilter": data_filter, "processing": processing}],
        },
        "output": {
            "width": WIDTH,
            "height": HEIGHT,
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
        },
        "evalscript": evalscript,
    }
    print(f"Downloading {collection} {date} -> {output.name}")
    response = requests.post(
        PROCESS_URL,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "image/tiff"},
        json=payload,
        timeout=300,
    )
    if not response.ok:
        print(response.text[:2000])
        response.raise_for_status()
    partial = output.with_suffix(".tif.part")
    partial.write_bytes(response.content)
    partial.replace(output)
    print(f"Saved {output.name} ({output.stat().st_size / 1048576:.1f} MiB)")


def classify_dataset(path: Path) -> str:
    name = path.name.lower()
    if "transformer" in name:
        return "transformer"
    if "sub_station" in name or "substation" in name:
        return "substation"
    if "tower" in name or "pylon" in name:
        return "tower"
    if "line" in name:
        return "power_line"
    return "power_source"


def clean_properties(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        str(key): value if value is None or isinstance(value, (str, int, float, bool)) else str(value)
        for key, value in properties.items()
    }


def load_assets(raw_dir: Path, aoi: Any, flood_geometry: Any) -> tuple[list[dict[str, Any]], dict[str, dict[str, int]]]:
    files = sorted(path for path in raw_dir.rglob("*.geojsonl") if path.is_file())
    if not files:
        raise FileNotFoundError(f"No extracted power datasets found under {raw_dir}")
    assets: list[dict[str, Any]] = []
    stats = {}
    for path in files:
        scanned = selected = 0
        asset_type = classify_dataset(path)
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                scanned += 1
                try:
                    feature = json.loads(line)
                    geometry = shape(feature.get("geometry"))
                except Exception:
                    continue
                if geometry.is_empty or not geometry.intersects(aoi):
                    continue
                clipped = geometry.intersection(aoi)
                if clipped.is_empty:
                    continue
                selected += 1
                properties = clean_properties(feature.get("properties") or {})
                source_id = feature.get("id") or properties.get("objectid") or line_number
                assets.append(
                    {
                        "asset_id": f"{path.name}:{source_id}",
                        "asset_type": asset_type,
                        "source_dataset": path.name,
                        "geometry": clipped,
                        "intersects_nrsc_flood": bool(clipped.intersects(flood_geometry)),
                        "properties": properties,
                    }
                )
        stats[path.name] = {"scanned": scanned, "selected": selected}
        if selected:
            print(f"{path.name}: selected {selected}")
    return assets, stats


def load_flood_geometry(path: Path, aoi: Any) -> tuple[Any, list[dict[str, Any]]]:
    feature_collection = json.loads(path.read_text())
    clipped_features = []
    geometries = []
    for feature in feature_collection["features"]:
        geometry = shape(feature["geometry"])
        if not geometry.intersects(aoi):
            continue
        clipped = geometry.intersection(aoi)
        if clipped.is_empty:
            continue
        geometries.append(clipped)
        clipped_features.append(
            {"type": "Feature", "geometry": mapping(clipped), "properties": clean_properties(feature.get("properties") or {})}
        )
    if not geometries:
        raise RuntimeError("The selected AOI has no NRSC flood polygons.")
    return unary_union(geometries), clipped_features


def render_sar(path: Path) -> Image.Image:
    with rasterio.open(path) as source:
        vv = source.read(1).astype(np.float32)
        valid = source.read(3) > 0
    db = 10.0 * np.log10(np.maximum(vv, 1e-10))
    normalized = np.clip((db + 25.0) / 25.0, 0, 1)
    normalized = np.power(normalized, 0.85)
    normalized[~valid] = 0
    grayscale = (normalized * 255).astype(np.uint8)
    return Image.fromarray(np.dstack([grayscale, grayscale, grayscale]), mode="RGB")


def render_optical(path: Path) -> Image.Image:
    with rasterio.open(path) as source:
        rgb = np.dstack([source.read(1), source.read(2), source.read(3)]).astype(np.float32)
        valid = (source.read(5) > 0) & np.all(np.isfinite(rgb), axis=2)
    output = np.zeros_like(rgb, dtype=np.float32)
    for channel in range(3):
        values = rgb[:, :, channel][valid]
        low, high = np.percentile(values, [2, 98])
        if high <= low:
            high = low + 1e-6
        output[:, :, channel] = np.clip((rgb[:, :, channel] - low) / (high - low), 0, 1)
    output = np.power(output, 0.82)
    output[~valid] = 0
    return Image.fromarray((output * 255).astype(np.uint8), mode="RGB")


def geometry_parts(geometry: Any) -> Iterable[Any]:
    if hasattr(geometry, "geoms") and geometry.geom_type not in {"LineString", "Point", "Polygon"}:
        for part in geometry.geoms:
            yield from geometry_parts(part)
    else:
        yield geometry


def asset_label(asset: dict[str, Any]) -> str:
    props = asset["properties"]
    if asset["asset_type"] == "transformer":
        capacity = props.get("capacity_kva")
        return f"Transformer{f' ({capacity} kVA)' if capacity else ''}"
    if asset["asset_type"] == "substation":
        return str(props.get("ss_name") or props.get("name") or props.get("asset") or "Substation")
    if asset["asset_type"] == "power_source":
        return str(props.get("plant_name") or props.get("name") or "Power source")
    if asset["asset_type"] == "tower":
        return "Transmission tower"
    tags = str(props.get("other_tags") or "")
    voltage = re.search(r'"voltage"=>"([^"]+)', tags)
    return f"Power line{f' ({voltage.group(1)} V)' if voltage else ''}"


def annotate_map(
    base: Image.Image,
    transform: Any,
    flood_mask: np.ndarray,
    flood_geometry: Any,
    assets: list[dict[str, Any]],
    flood_fill: bool,
) -> Image.Image:
    image = base.copy()
    if flood_fill:
        array = np.asarray(image).copy()
        color = np.array([53, 214, 255], dtype=np.uint16)
        array[flood_mask] = ((array[flood_mask].astype(np.uint16) * 72 + color * 28) // 100).astype(np.uint8)
        image = Image.fromarray(array)
    draw = ImageDraw.Draw(image)
    regular = get_font(15)
    small = get_font(13)

    def pixel(lon: float, lat: float) -> tuple[int, int]:
        col, row = (~transform) * (lon, lat)
        return int(round(col)), int(round(row))

    def draw_line_geometry(geometry: Any, fill: str, width: int) -> None:
        for part in geometry_parts(geometry):
            if part.geom_type in {"LineString", "LinearRing"}:
                points = [pixel(coord[0], coord[1]) for coord in part.coords]
                if len(points) > 1:
                    draw.line(points, fill="#171717", width=width + 3, joint="curve")
                    draw.line(points, fill=fill, width=width, joint="curve")
            elif part.geom_type == "Polygon":
                points = [pixel(coord[0], coord[1]) for coord in part.exterior.coords]
                draw.line(points, fill=fill, width=width, joint="curve")

    # Flood boundaries remain visible even on cloudy optical imagery.
    draw_line_geometry(flood_geometry.boundary, COLORS["flood"], 3)

    for asset in [item for item in assets if item["asset_type"] == "power_line"]:
        draw_line_geometry(asset["geometry"], COLORS["power_line"], 4 if asset["intersects_nrsc_flood"] else 3)

    label_positions = []
    for asset in [item for item in assets if item["asset_type"] != "power_line"]:
        point = asset["geometry"].representative_point()
        x, y = pixel(point.x, point.y)
        color = COLORS[asset["asset_type"]]
        if asset["asset_type"] == "transformer":
            draw.ellipse((x - 7, y - 7, x + 7, y + 7), fill=color, outline="white", width=2)
        elif asset["asset_type"] == "substation":
            draw.rectangle((x - 8, y - 8, x + 8, y + 8), fill=color, outline="white", width=2)
        elif asset["asset_type"] == "power_source":
            draw.polygon([(x, y - 10), (x - 9, y + 8), (x + 9, y + 8)], fill=color, outline="white")
        else:
            draw.polygon([(x, y - 8), (x - 8, y), (x, y + 8), (x + 8, y)], fill=color, outline="white")
        label = asset_label(asset)
        label_positions.append((x + 10, y - 10, label, color))

    for x, y, label, color in label_positions:
        bbox = draw.textbbox((x, y), label, font=small)
        draw.rounded_rectangle((bbox[0] - 4, bbox[1] - 3, bbox[2] + 4, bbox[3] + 3), radius=4, fill=(8, 13, 20), outline=color, width=1)
        draw.text((x, y), label, fill="white", font=small)

    # North arrow and approximate 2 km scale bar.
    draw.polygon([(974, 40), (964, 65), (974, 59), (984, 65)], fill="white", outline="#111111")
    draw.text((967, 16), "N", fill="white", stroke_width=2, stroke_fill="#111111", font=regular)
    metres_per_pixel = (RADIUS_KM * 2000) / WIDTH
    bar = int(round(2000 / metres_per_pixel))
    x0, y0 = 45, 970
    draw.line((x0, y0, x0 + bar, y0), fill="#111111", width=8)
    draw.line((x0, y0, x0 + bar, y0), fill="white", width=4)
    draw.text((x0, y0 - 25), "2 km", fill="white", stroke_width=2, stroke_fill="#111111", font=small)
    return image


def make_panel(image: Image.Image, title: str, subtitle: str) -> Image.Image:
    panel = Image.new("RGB", (1080, 1135), "#0B1118")
    draw = ImageDraw.Draw(panel)
    panel.paste(image, (28, 62))
    draw.text((28, 17), title, fill="white", font=get_font(25, bold=True))
    draw.text((28, 1095), subtitle, fill="#B9C5D1", font=get_font(15))
    return panel


def make_composite(panels: list[Image.Image], output: Path, counts: Counter, crossing_lines: int) -> None:
    canvas = Image.new("RGB", (2200, 2460), "#071019")
    draw = ImageDraw.Draw(canvas)
    draw.text((45, 28), "Kerala Flood & Electrical Infrastructure — August 2026", fill="white", font=get_font(38, bold=True))
    draw.text((45, 78), "15 km AOI near Eloor/Ernakulam • identical extent in every panel", fill="#AFC1D2", font=get_font(21))
    positions = [(15, 125), (1105, 125), (15, 1270), (1105, 1270)]
    for panel, position in zip(panels, positions):
        canvas.paste(panel, position)

    legend_y = 2414
    draw.line((45, legend_y - 25, 2155, legend_y - 25), fill="#263746", width=2)
    legend = [
        (COLORS["flood"], "NRSC flood extent"),
        (COLORS["power_line"], f"Power lines ({counts['power_line']}; {crossing_lines} intersect flood)"),
        (COLORS["transformer"], f"Transformers ({counts['transformer']})"),
        (COLORS["substation"], f"Substations ({counts['substation']})"),
        (COLORS["power_source"], f"Power sources ({counts['power_source']})"),
    ]
    x = 45
    for color, label in legend:
        draw.rectangle((x, legend_y, x + 18, legend_y + 18), fill=color)
        draw.text((x + 26, legend_y - 2), label, fill="#DCE6EE", font=get_font(14))
        x += 26 + int(draw.textlength(label, font=get_font(14))) + 32
    canvas.save(output, optimize=True)


def write_geojson(path: Path, assets: list[dict[str, Any]]) -> None:
    features = []
    for asset in assets:
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(asset["geometry"]),
                "properties": {
                    "asset_id": asset["asset_id"],
                    "asset_type": asset["asset_type"],
                    "source_dataset": asset["source_dataset"],
                    "intersects_nrsc_flood": asset["intersects_nrsc_flood"],
                    **asset["properties"],
                },
            }
        )
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}) + "\n")


def main() -> int:
    args = parse_args()
    project = args.project_dir.resolve()
    showcase = project / "power_mapping" / "showcase"
    data_dir = showcase / "data"
    output_dir = showcase / "output"
    data_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    load_dotenv(project / ".env")
    client_id = os.getenv("client_id") or os.getenv("CDSE_CLIENT_ID")
    client_secret = os.getenv("client_secret") or os.getenv("CDSE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError("Copernicus client_id/client_secret were not found in .env")

    bbox = bbox_for_radius(CENTER_LAT, CENTER_LON, RADIUS_KM)
    aoi = box(*bbox)
    transform = from_bounds(*bbox, WIDTH, HEIGHT)
    print("AOI bbox:", bbox)

    flood_geometry, flood_features = load_flood_geometry(project / "kerala_flood_09082026.geojson", aoi)
    assets, source_stats = load_assets(project / "power_mapping" / "data" / "raw", aoi, flood_geometry)
    counts = Counter(asset["asset_type"] for asset in assets)
    crossing_lines = sum(asset["asset_type"] == "power_line" and asset["intersects_nrsc_flood"] for asset in assets)
    print("AOI assets:", dict(counts), "flood-crossing lines:", crossing_lines)

    flood_mask = rasterize(
        [(mapping(flood_geometry), 1)], out_shape=(HEIGHT, WIDTH), transform=transform,
        fill=0, all_touched=True, dtype="uint8"
    ).astype(bool)

    files = {
        "s1_pre": data_dir / "sentinel1_pre_20260729.tif",
        "s1_flood": data_dir / "sentinel1_flood_20260810.tif",
        "s2_pre": data_dir / "sentinel2_pre_20260724.tif",
        "s2_flood": data_dir / "sentinel2_flood_20260810.tif",
    }
    token = get_token(client_id, client_secret)
    download_product(token, "sentinel-1-grd", S1_PRE_DATE, bbox, files["s1_pre"], S1_EVALSCRIPT, args.force_download)
    download_product(token, "sentinel-1-grd", S1_FLOOD_DATE, bbox, files["s1_flood"], S1_EVALSCRIPT, args.force_download)
    download_product(token, "sentinel-2-l2a", S2_PRE_DATE, bbox, files["s2_pre"], S2_EVALSCRIPT, args.force_download)
    download_product(token, "sentinel-2-l2a", S2_FLOOD_DATE, bbox, files["s2_flood"], S2_EVALSCRIPT, args.force_download)

    rendered = {
        "s1_pre": annotate_map(render_sar(files["s1_pre"]), transform, flood_mask, flood_geometry, assets, False),
        "s1_flood": annotate_map(render_sar(files["s1_flood"]), transform, flood_mask, flood_geometry, assets, True),
        "s2_pre": annotate_map(render_optical(files["s2_pre"]), transform, flood_mask, flood_geometry, assets, False),
        "s2_flood": annotate_map(render_optical(files["s2_flood"]), transform, flood_mask, flood_geometry, assets, True),
    }
    panel_specs = [
        ("s1_pre", "Sentinel-1 SAR — Before", "29 Jul 2026 • VV backscatter • flood boundary shown for reference"),
        ("s1_flood", "Sentinel-1 SAR — Flood Event", "10 Aug 2026 00:40 UTC • NRSC flood fill + electrical infrastructure"),
        ("s2_pre", "Sentinel-2 True Colour — Before", "24 Jul 2026 • lowest-cloud pre-event acquisition for this tile"),
        ("s2_flood", "Sentinel-2 True Colour — Flood Event", "10 Aug 2026 • cloud affected (tile metadata: 65.73%)"),
    ]
    panels = []
    for key, title, subtitle in panel_specs:
        rendered[key].save(output_dir / f"{key}_overlay.png", optimize=True)
        panel = make_panel(rendered[key], title, subtitle)
        panel.save(output_dir / f"{key}_panel.png", optimize=True)
        panels.append(panel)
    make_composite(panels, output_dir / "final_flood_power_map.png", counts, crossing_lines)

    write_geojson(output_dir / "electrical_assets_showcase.geojson", assets)
    (output_dir / "nrsc_flood_showcase.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": flood_features}) + "\n"
    )
    metadata = {
        "center": {"lat": CENTER_LAT, "lon": CENTER_LON},
        "bbox": bbox,
        "dimensions": [WIDTH, HEIGHT],
        "aoi_width_km": RADIUS_KM * 2,
        "dates": {"sentinel1_pre": S1_PRE_DATE, "sentinel1_flood": S1_FLOOD_DATE, "sentinel2_pre": S2_PRE_DATE, "sentinel2_flood": S2_FLOOD_DATE},
        "assets_by_type": dict(counts),
        "power_lines_intersecting_nrsc_flood": crossing_lines,
        "nrsc_flood_pixels": int(flood_mask.sum()),
        "source_stats": source_stats,
        "notes": [
            "NRSC polygons are the official 09 Aug 2026 18:00 flood extent.",
            "Sentinel-1 flood observation is approximately 6 h 40 min later.",
            "Sentinel-2 flood imagery is cloud affected; SAR is the primary event observation.",
            "Electrical assets are public release records and are not field-validated completeness data.",
        ],
    }
    (output_dir / "showcase_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps({key: metadata[key] for key in ["center", "bbox", "assets_by_type", "power_lines_intersecting_nrsc_flood", "nrsc_flood_pixels"]}, indent=2))
    print("Final image:", output_dir / "final_flood_power_map.png")

    if args.cleanup_national_power_cache:
        raw_dir = project / "power_mapping" / "data" / "raw"
        if raw_dir.is_dir() and raw_dir.resolve().is_relative_to(project):
            shutil.rmtree(raw_dir)
            print(f"Removed reproducible national cache: {raw_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
