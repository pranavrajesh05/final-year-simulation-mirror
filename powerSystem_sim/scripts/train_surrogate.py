"""Train the XGBoost surrogate and MLP baseline on data/ml/dataset.csv.gz.

Usage: .venv/bin/python powerSystem_sim/scripts/train_surrogate.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config  # noqa: E402
from backend.ml.train import train  # noqa: E402

if __name__ == "__main__":
    m = train()
    d = m["dataset"]
    print(f"dataset: {d['samples']} samples / {d['scenarios']} scenarios (test {d['test_scenarios']} unseen scenarios)")
    for t, r in m["regression"].items():
        print(f"  {r['label']:<36} XGB R2={r['xgboost']['R2']:.3f} MAE={r['xgboost']['MAE']:.4f} | MLP R2={r['mlp']['R2']:.3f}")
    c = m["classification"]["y_feasible"]
    print(f"  feasibility  XGB acc={c['xgboost']['accuracy']:.3f} AUC={c['xgboost']['roc_auc']:.3f} "
          f"unsafe-rate={c['xgboost']['unsafe_rate_of_predicted_feasible']:.3f} | MLP acc={c['mlp']['accuracy']:.3f}")
    for name, r in m["ranking"].items():
        print(f"  ranking {name}: top1={r['top1_agreement']:.3f} best-in-top{config.TOP_K}={r[f'best_in_top{config.TOP_K}']:.3f} over {r['decisions']} decisions")
    print(f"  latency: XGB {m['latency']['xgboost']['ms_per_50_candidates']:.2f} ms / 50 candidates; "
          f"AC {m['latency']['reference_ac_power_flow_ms_per_candidate']:.1f} ms / candidate")
    print(f"models -> {config.MODEL_DIR}")
