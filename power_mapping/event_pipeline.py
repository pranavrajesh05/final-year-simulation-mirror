#!/usr/bin/env python3
"""Storage-bounded NRSC + Sentinel flood-event ingestion.

NRSC/NDEM publishes event notices publicly, but vector-product downloads may be
portal/session restricted.  This runner therefore discovers the public timeline
and ingests one or more explicit NRSC GeoJSON/WFS exports without pretending a
private download endpoint is public. Sentinel imagery is discovered and rendered
through the official Copernicus Data Space APIs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
import requests
from shapely.geometry import box, mapping, shape


ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "power_mapping" / "integration_data" / "events"
NDEM_URL = "https://ndem.nrsc.gov.in/"
NDEM_FEED = "https://ndem.nrsc.gov.in/documents/ndemV5/API/dbFetch.php?module=getActiveFloods"
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CATALOG_URL = "https://sh.dataspace.copernicus.eu/catalog/v1/search"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
MAX_DOWNLOAD_BYTES = 350 * 1024 * 1024

S1_VIS = """//VERSION=3
function setup(){return {input:[{bands:[\"VV\",\"VH\",\"dataMask\"]}],output:{bands:4,sampleType:\"UINT8\"}}}
function evaluatePixel(s){let v=Math.max(0,Math.min(1,(10*Math.log(s.VV)/Math.LN10+25)/25));let h=Math.max(0,Math.min(1,(10*Math.log(s.VH)/Math.LN10+32)/27));return [255*v,255*h,255*(0.65*v+0.35*h),255*s.dataMask]}
"""
S2_VIS = """//VERSION=3
function setup(){return {input:[{bands:[\"B04\",\"B03\",\"B02\",\"dataMask\"]}],output:{bands:4,sampleType:\"UINT8\"}}}
function evaluatePixel(s){return [255*Math.min(1,2.5*s.B04),255*Math.min(1,2.5*s.B03),255*Math.min(1,2.5*s.B02),255*s.dataMask]}
"""


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(); self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip(): self.parts.append(" ".join(data.split()))


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")[:60]


def discover_ndem(timeout: int = 45) -> list[dict[str, str]]:
    response = requests.get(NDEM_FEED, timeout=timeout, headers={"User-Agent": "flood-grid-research/1.0"})
    response.raise_for_status()
    rows = []
    for item in response.json().get("latestFlood", []):
        geoserver = item["geourl"].rsplit("/wms", 1)[0]
        wfs = requests.Request("GET", f"{geoserver}/ows", params={
            "service": "WFS", "version": "1.0.0", "request": "GetFeature",
            "typeName": item["layerurl"], "outputFormat": "application/json",
        }).prepare().url
        rows.append({
            "title": f'{item["event"]} — {item["layer_date"]}', "event_id": item["event_id"],
            "event": item["event"], "layer_date": item["layer_date"], "layer": item["layerurl"],
            "bbox": [float(item["minx"]), float(item["miny"]), float(item["maxx"]), float(item["maxy"])],
            "satellite": item.get("satellite"), "wfs_url": wfs, "source": NDEM_FEED,
        })
    return rows


def get_token() -> str:
    load_dotenv(ROOT / ".env")
    client_id = os.getenv("CDSE_CLIENT_ID") or os.getenv("client_id")
    secret = os.getenv("CDSE_CLIENT_SECRET") or os.getenv("client_secret")
    if not client_id or not secret:
        raise RuntimeError("Set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET in .env (never commit that file).")
    response = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": client_id,
                                              "client_secret": secret}, timeout=60)
    response.raise_for_status()
    return response.json()["access_token"]


def fetch_json(source: str, destination: Path) -> dict:
    parsed = urlparse(source)
    if parsed.scheme in {"http", "https"}:
        response = requests.get(source, timeout=120, headers={"User-Agent": "flood-grid-research/1.0"})
        response.raise_for_status(); data = response.json()
    else:
        data = json.loads(Path(source).expanduser().read_text())
    if data.get("type") != "FeatureCollection":
        raise ValueError(f"NRSC snapshot must be GeoJSON FeatureCollection: {source}")
    destination.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    return data


def clip_geojson(data: dict, bbox: list[float]) -> dict:
    area = box(*bbox); features = []
    for feature in data.get("features", []):
        geom = shape(feature["geometry"])
        if geom.is_empty or not geom.intersects(area): continue
        clipped = geom.intersection(area)
        features.append({"type": "Feature", "geometry": mapping(clipped), "properties": feature.get("properties") or {}})
    return {"type": "FeatureCollection", "features": features}


def catalog(token: str, collection: str, bbox: list[float], start: str, end: str) -> list[dict]:
    payload = {"bbox": bbox, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
               "collections": [collection], "limit": 100}
    response = requests.post(CATALOG_URL, headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=90)
    response.raise_for_status()
    return sorted(response.json().get("features", []), key=lambda row: row.get("properties", {}).get("datetime", ""))


def thin_dates(items: list[dict], limit: int) -> list[str]:
    dates = []
    for item in items:
        value = item.get("properties", {}).get("datetime")
        if value and value[:10] not in dates: dates.append(value[:10])
    if len(dates) <= limit: return dates
    indexes = {round(i * (len(dates) - 1) / (limit - 1)) for i in range(limit)}
    return [dates[i] for i in sorted(indexes)]


def download_visual(token: str, collection: str, date: str, bbox: list[float], output: Path,
                    width: int, evalscript: str) -> None:
    if output.exists(): return
    data_filter: dict[str, Any] = {"timeRange": {"from": f"{date}T00:00:00Z", "to": f"{date}T23:59:59Z"}}
    processing: dict[str, Any] = {}
    if collection == "sentinel-1-grd":
        data_filter.update({"acquisitionMode": "IW", "polarization": "DV"})
        processing.update({"orthorectify": True, "backCoeff": "GAMMA0_TERRAIN"})
    else:
        data_filter.update({"maxCloudCoverage": 100, "mosaickingOrder": "leastCC"})
    payload = {
        "input": {"bounds": {"bbox": bbox, "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
                  "data": [{"type": collection, "dataFilter": data_filter, "processing": processing}]},
        "output": {"width": width, "height": width, "responses": [{"identifier": "default", "format": {"type": "image/png"}}]},
        "evalscript": evalscript,
    }
    response = requests.post(PROCESS_URL, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                             json=payload, timeout=300)
    response.raise_for_status()
    if len(response.content) > MAX_DOWNLOAD_BYTES: raise RuntimeError("Single response exceeded the storage safety limit")
    partial = output.with_suffix(".part"); partial.write_bytes(response.content); partial.replace(output)


def parse_snapshot(value: str) -> tuple[str, str]:
    try: stamp, source = value.split("=", 1)
    except ValueError as exc: raise argparse.ArgumentTypeError("Use ISO_TIMESTAMP=PATH_OR_URL") from exc
    return stamp, source


def ingest(args: argparse.Namespace) -> Path:
    event_dir = EVENTS / args.event_id
    event_dir.mkdir(parents=True, exist_ok=True)
    snapshots = []
    for index, (stamp, source) in enumerate(args.nrsc_snapshot, start=1):
        raw = fetch_json(source, event_dir / f"nrsc_{index:02d}_raw.geojson")
        clipped = clip_geojson(raw, args.bbox)
        path = event_dir / f"nrsc_{index:02d}.geojson"
        path.write_text(json.dumps(clipped, separators=(",", ":")) + "\n")
        snapshots.append({"timestamp": stamp, "path": path.name, "features": len(clipped["features"]), "source": source})

    sentinel: dict[str, list[dict]] = {"sentinel-1-grd": [], "sentinel-2-l2a": []}
    if not args.no_sentinel:
        token = get_token()
        for collection, evalscript in (("sentinel-1-grd", S1_VIS), ("sentinel-2-l2a", S2_VIS)):
            items = catalog(token, collection, args.bbox, args.start, args.end)
            for date in thin_dates(items, args.max_acquisitions):
                name = f"{collection}_{date}.png"
                download_visual(token, collection, date, args.bbox, event_dir / name, args.image_size, evalscript)
                sentinel[collection].append({"date": date, "path": name})

    manifest = {
        "schema_version": 1, "event_id": args.event_id, "name": args.name,
        "region": args.region, "bbox": args.bbox, "start": args.start, "end": args.end,
        "claim": "NRSC flood observations plus co-temporal Sentinel context; exposure is not confirmed component failure.",
        "nrsc_snapshots": snapshots, "sentinel": sentinel,
        "simulation_ready": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "storage_policy": {"max_acquisitions_per_collection": args.max_acquisitions,
                           "image_size_px": args.image_size, "raw_sentinel_retained": False},
    }
    path = event_dir / "manifest.json"; path.write_text(json.dumps(manifest, indent=2) + "\n")
    return path


def parse_ndem_date(value: str) -> datetime:
    cleaned = re.sub(r"\s*hrs?\s*$", "", value.strip(), flags=re.I)
    for pattern in ("%d-%m-%Y %H%M", "%d-%m-%Y"):
        try: return datetime.strptime(cleaned, pattern)
        except ValueError: pass
    raise ValueError(f"Unsupported NDEM layer date: {value}")


def ingest_ndem(args: argparse.Namespace) -> Path:
    rows = [row for row in discover_ndem() if row["event_id"] == args.ndem_event_id]
    if not rows: raise ValueError(f"No current public NDEM layers found for {args.ndem_event_id!r}")
    rows.sort(key=lambda row: parse_ndem_date(row["layer_date"]))
    west = min(row["bbox"][0] for row in rows); south = min(row["bbox"][1] for row in rows)
    east = max(row["bbox"][2] for row in rows); north = max(row["bbox"][3] for row in rows)
    dates = [parse_ndem_date(row["layer_date"]) for row in rows]
    start = (min(dates) - timedelta(days=args.pre_event_days)).date().isoformat()
    end = (max(dates) + timedelta(days=1)).date().isoformat()
    generated = argparse.Namespace(
        event_id=slug(args.ndem_event_id), name=f'{rows[0]["event"]} ({min(dates).year})',
        region=rows[0]["event"].replace(" Flood", ""), bbox=[west, south, east, north],
        start=start, end=end,
        nrsc_snapshot=[(date.replace(tzinfo=timezone.utc).isoformat(), row["wfs_url"]) for date, row in zip(dates, rows)],
        max_acquisitions=args.max_acquisitions, image_size=args.image_size, no_sentinel=args.no_sentinel,
    )
    return ingest(generated)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__); subs = result.add_subparsers(dest="command", required=True)
    discover = subs.add_parser("discover", help="Read current public NDEM flood-event notices")
    discover.add_argument("--json", action="store_true")
    ndem = subs.add_parser("ingest-ndem", help="Download a current NDEM event timeline and matching Sentinel imagery")
    ndem.add_argument("--ndem-event-id", required=True)
    ndem.add_argument("--pre-event-days", type=int, default=12, choices=range(3, 31))
    ndem.add_argument("--max-acquisitions", type=int, default=6, choices=range(2, 13))
    ndem.add_argument("--image-size", type=int, default=768, choices=(512, 768, 1024))
    ndem.add_argument("--no-sentinel", action="store_true")
    run = subs.add_parser("ingest", help="Ingest a timestamped NRSC flood timeline and matching Sentinel views")
    run.add_argument("--event-id", required=True, type=slug); run.add_argument("--name", required=True)
    run.add_argument("--region", required=True); run.add_argument("--bbox", required=True, type=float, nargs=4,
                                                                    metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    run.add_argument("--start", required=True); run.add_argument("--end", required=True)
    run.add_argument("--nrsc-snapshot", required=True, action="append", type=parse_snapshot,
                     help="Repeatable ISO_TIMESTAMP=PATH_OR_URL")
    run.add_argument("--max-acquisitions", type=int, default=6, choices=range(2, 13))
    run.add_argument("--image-size", type=int, default=768, choices=(512, 768, 1024))
    run.add_argument("--no-sentinel", action="store_true", help="Prepare NRSC data only; useful before credentials exist")
    return result


def main() -> int:
    args = parser().parse_args()
    if args.command == "discover":
        rows = discover_ndem(); print(json.dumps(rows, indent=2) if args.json else "\n".join(row["title"] for row in rows)); return 0
    if args.command == "ingest-ndem":
        print(ingest_ndem(args)); return 0
    print(ingest(args)); return 0


if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception as exc:
        print(f"event pipeline failed: {type(exc).__name__}: {exc}", file=sys.stderr); raise SystemExit(2)
