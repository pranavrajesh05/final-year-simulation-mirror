"""Generate the surrogate training dataset from a seeded random N-k ensemble.

Usage: .venv/bin/python powerSystem_sim/scripts/generate_dataset.py --scenarios 240
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ml.dataset import DATASET_PATH, generate  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", type=int, default=240)
    ap.add_argument("--seed0", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args()
    df = generate(args.scenarios, args.seed0, args.workers)
    print(f"samples={len(df)} scenarios={df.scenario.nunique()} feasible_rate={df.y_feasible.mean():.3f}")
    print(f"written {DATASET_PATH}")
