"""Download the public datasets used by the simulator and write data/SOURCES.json.

Usage: .venv/bin/python powerSystem_sim/scripts/fetch_data.py [--pfdelta] [--pfdelta-samples 300]
Small files (PGLib, RTS-GMLC) are committed; the PFΔ archive (1.6 GB) is optional.
"""

import argparse
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config  # noqa: E402
from backend.provenance import SOURCES, write_manifest  # noqa: E402


def fetch(url, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"ok (cached) {dest}")
        return
    print(f"downloading {url}")
    urllib.request.urlretrieve(url, dest)


def pfdelta(samples: int):
    archive = config.DATA_DIR / "external" / "case57.tar.gz"
    url = next(s["url"] for s in SOURCES if s["id"] == "pfdelta_case57")
    if not archive.exists():
        archive.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl", "-L", "--http1.1", "--retry", "5", "-C", "-", "-o", str(archive), url], check=True)
    target = config.DATA_DIR / "external" / "pfdelta"
    counts = {"n-1": 0, "n-2": 0}
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            parts = member.name.split("/")
            if len(parts) == 4 and parts[2] == "raw" and parts[1] in counts and counts[parts[1]] < samples:
                tar.extract(member, target)
                counts[parts[1]] += 1
            if all(v >= samples for v in counts.values()):
                break
    print(f"PFΔ samples extracted: {counts}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pfdelta", action="store_true")
    ap.add_argument("--pfdelta-samples", type=int, default=300)
    args = ap.parse_args()
    for s in SOURCES:
        if s["url"] and s["id"] != "pfdelta_case57":
            fetch(s["url"], config.ROOT / s["local"])
    if args.pfdelta:
        pfdelta(args.pfdelta_samples)
    write_manifest()
    print(f"written {config.DATA_DIR / 'SOURCES.json'}")
