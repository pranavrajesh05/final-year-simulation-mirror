#!/usr/bin/env python3
"""Add Sentinel-1 SAR and Sentinel-2 optical imagery to existing event manifests.

Reads each event directory, discovers available Sentinel imagery via the CDSE
catalog for the event date range, downloads up to max_acquisitions images per
collection, and updates the manifest sentinel field.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "power_mapping" / "integration_data" / "events"
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CATALOG_URL = "https://sh.dataspace.copernicus.eu/catalog/v1/search"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"

S1_VIS = """//VERSION=3
function setup(){return {input:[{bands:["VV","VH","dataMask"]}],output:{bands:4,sampleType:"UINT8"}}}
function evaluatePixel(s){let v=Math.max(0,Math.min(1,(10*Math.log(s.VV)/Math.LN10+25)/25));let h=Math.max(0,Math.min(1,(10*Math.log(s.VH)/Math.LN10+32)/27));return [255*v,255*h,255*(0.65*v+0.35*h),255*s.dataMask]}
"""
S2_VIS = """//VERSION=3
function setup(){return {input:[{bands:["B04","B03","B02","dataMask"]}],output:{bands:4,sampleType:"UINT8"}}}
function evaluatePixel(s){return [255*Math.min(1,2.5*s.B04),255*Math.min(1,2.5*s.B03),255*Math.min(1,2.5*s.B02),255*s.dataMask]}
"""


def get_token() -> str:
    load_dotenv(ROOT / ".env")
    client_id = (os.environ.get("CDSE_CLIENT_ID") or os.environ.get("client_id", "")).strip('"')
    client_secret = (os.environ.get("CDSE_CLIENT_SECRET") or os.environ.get("client_secret", "")).strip('"')
    if not client_id or not client_secret:
        raise RuntimeError("CDSE credentials not found in .env (expected client_id/client_secret or CDSE_CLIENT_ID/CDSE_CLIENT_SECRET)")
    resp = requests.post(TOKEN_URL, data={
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }, timeout=30)
    resp.raise_for_status()
    return resp.json()["access_token"]


def catalog_dates(token: str, collection: str, bbox: list[float], start: str, end: str, limit: int) -> list[str]:
    payload = {
        "bbox": bbox,
        "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
        "collections": [collection],
        "limit": 100,
    }
    resp = requests.post(CATALOG_URL, headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=90)
    resp.raise_for_status()
    features = resp.json().get("features", [])
    dates: list[str] = []
    for f in sorted(features, key=lambda x: x.get("properties", {}).get("datetime", "")):
        d = (f.get("properties", {}).get("datetime") or "")[:10]
        if d and d not in dates:
            dates.append(d)
    # evenly thin to limit
    if len(dates) <= limit:
        return dates
    idxs = {round(i * (len(dates) - 1) / (limit - 1)) for i in range(limit)}
    return [dates[i] for i in sorted(idxs)]


def download_image(token: str, collection: str, date: str, bbox: list[float],
                   out: Path, width: int, evalscript: str) -> bool:
    if out.exists():
        return True
    data_filter: dict[str, Any] = {"timeRange": {"from": f"{date}T00:00:00Z", "to": f"{date}T23:59:59Z"}}
    processing: dict[str, Any] = {}
    if collection == "sentinel-1-grd":
        data_filter.update({"acquisitionMode": "IW", "polarization": "DV"})
        processing.update({"orthorectify": True, "backCoeff": "GAMMA0_TERRAIN"})
    else:
        data_filter.update({"maxCloudCoverage": 100, "mosaickingOrder": "leastCC"})
    payload = {
        "input": {
            "bounds": {"bbox": bbox, "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
            "data": [{"type": collection, "dataFilter": data_filter, "processing": processing}],
        },
        "output": {
            "width": width, "height": width,
            "responses": [{"identifier": "default", "format": {"type": "image/png"}}],
        },
        "evalscript": evalscript,
    }
    try:
        resp = requests.post(
            PROCESS_URL,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json=payload, timeout=300,
        )
        resp.raise_for_status()
        partial = out.with_suffix(".part")
        partial.write_bytes(resp.content)
        partial.replace(out)
        return True
    except Exception as e:
        print(f"    WARN: {date} failed — {e}", file=sys.stderr)
        return False


def process_event(event_id: str, token: str, max_acq: int = 6, width: int = 768) -> None:
    event_dir = EVENTS / event_id
    manifest_path = event_dir / "manifest.json"
    if not manifest_path.exists():
        print(f"  SKIP {event_id} — no manifest.json")
        return
    manifest = json.loads(manifest_path.read_text())
    bbox = manifest["bbox"]  # [west, south, east, north]
    start = manifest["start"]
    end = manifest["end"]

    sentinel: dict[str, list[dict]] = manifest.get("sentinel", {"sentinel-1-grd": [], "sentinel-2-l2a": []})
    changed = False

    for collection, evalscript in (("sentinel-1-grd", S1_VIS), ("sentinel-2-l2a", S2_VIS)):
        existing_dates = {row["date"] for row in sentinel.get(collection, [])}
        print(f"  {collection}: cataloguing {start}..{end} …", flush=True)
        try:
            dates = catalog_dates(token, collection, bbox, start, end, max_acq)
        except Exception as e:
            print(f"    catalog failed: {e}", file=sys.stderr)
            continue
        print(f"    found {len(dates)} dates: {dates}")
        new_rows: list[dict] = list(sentinel.get(collection, []))
        for date in dates:
            if date in existing_dates:
                continue
            filename = f"{collection}_{date}.png"
            out = event_dir / filename
            print(f"    downloading {date} …", end=" ", flush=True)
            ok = download_image(token, collection, date, bbox, out, width, evalscript)
            print("ok" if ok else "failed")
            if ok:
                new_rows.append({"date": date, "path": filename})
                changed = True
        new_rows.sort(key=lambda r: r["date"])
        sentinel[collection] = new_rows

    if changed:
        manifest["sentinel"] = sentinel
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
        print(f"  manifest updated")


def main() -> None:
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--event-id", nargs="*", help="Specific event IDs (default: all)")
    p.add_argument("--max-acquisitions", type=int, default=6)
    p.add_argument("--image-size", type=int, default=768)
    args = p.parse_args()

    print("Obtaining CDSE token …")
    token = get_token()
    print("Token obtained.")

    if args.event_id:
        event_ids = args.event_id
    else:
        event_ids = [d.name for d in sorted(EVENTS.iterdir()) if d.is_dir() and (d / "manifest.json").exists()]

    print(f"Processing {len(event_ids)} event(s): {event_ids}\n")
    for eid in event_ids:
        print(f"=== {eid} ===")
        process_event(eid, token, args.max_acquisitions, args.image_size)
        print()


if __name__ == "__main__":
    main()
