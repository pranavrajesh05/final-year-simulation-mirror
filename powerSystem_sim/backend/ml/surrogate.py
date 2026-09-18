"""Surrogate predictor used by the hybrid_ml policy (architecture block 7)."""

from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
from xgboost import XGBClassifier, XGBRegressor

from backend import config
from backend.ml.features import FEATURE_NAMES, candidate_features


class Surrogate:
    def __init__(self, model_dir=config.MODEL_DIR):
        meta = json.loads((model_dir / "metrics.json").read_text())
        if meta["feature_names"] != FEATURE_NAMES:
            raise RuntimeError("Surrogate was trained on a different feature set; retrain.")
        self.reg = {}
        for target in ("y_S", "y_dL_mw", "y_vmin_pu", "y_max_loading_pct"):
            m = XGBRegressor()
            m.load_model(str(model_dir / f"xgb_{target}.json"))
            self.reg[target] = m
        self.clf = XGBClassifier()
        self.clf.load_model(str(model_dir / "xgb_feasible.json"))
        self.metrics = meta

    def predict(self, net, book, pre, cands) -> list[dict]:
        if not cands:
            return []
        X = candidate_features(net, book, pre, cands)
        S = self.reg["y_S"].predict(X)
        dL = self.reg["y_dL_mw"].predict(X)
        vmin = self.reg["y_vmin_pu"].predict(X)
        ld = self.reg["y_max_loading_pct"].predict(X)
        pf = self.clf.predict_proba(X)[:, 1]
        return [{"S": float(S[i]), "dL_mw": float(dL[i]), "vmin_pu": float(vmin[i]),
                 "max_loading_pct": float(ld[i]), "p_feasible": float(pf[i])} for i in range(len(cands))]


@lru_cache(maxsize=1)
def load_surrogate():
    if not (config.MODEL_DIR / "metrics.json").exists():
        return None
    return Surrogate()
