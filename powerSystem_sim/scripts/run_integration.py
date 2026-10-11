#!/usr/bin/env python3
"""Run a compact geo-to-IEEE ensemble and one full representative simulation."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.integration.mapper import PROFILES  # noqa: E402
from backend.integration.pipeline import run_ensemble  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, default="expected")
    parser.add_argument("--ensemble-size", type=int, default=30)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--policy", default="hybrid_ml")
    parser.add_argument("--min-free-gb", type=float, default=8.0)
    args = parser.parse_args()
    free_gb = shutil.disk_usage(Path.cwd()).free / (1024 ** 3)
    if free_gb < args.min_free_gb:
        raise RuntimeError(f"Free space {free_gb:.2f} GB is below the {args.min_free_gb:.2f} GB safety floor")
    result = run_ensemble(args.profile, args.ensemble_size, args.seed, args.policy)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
