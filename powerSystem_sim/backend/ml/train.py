"""Train and evaluate the surrogate models (XGBoost primary, MLP baseline).

Split: GroupShuffleSplit by scenario (no scenario appears in both train and
test), so reported accuracy reflects unseen damage patterns.
"""

from __future__ import annotations

import json
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, f1_score, mean_absolute_error, mean_squared_error, precision_score,
                             r2_score, recall_score, roc_auc_score)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier, XGBRegressor

from backend import config
from backend.ml.dataset import DATASET_PATH
from backend.ml.features import FEATURE_NAMES

REG_TARGETS = {"y_S": "score S(a)", "y_dL_mw": "delta served load (MW)", "y_vmin_pu": "post-action Vmin (pu)",
               "y_max_loading_pct": "post-action max line loading (%)"}
SEED = 42


def _xgb_reg():
    return XGBRegressor(n_estimators=400, max_depth=6, learning_rate=0.05, subsample=0.9, colsample_bytree=0.9,
                        random_state=SEED, n_jobs=4, tree_method="hist")


def _xgb_clf(pos_weight):
    return XGBClassifier(n_estimators=400, max_depth=6, learning_rate=0.05, subsample=0.9, colsample_bytree=0.9,
                         random_state=SEED, n_jobs=4, tree_method="hist", scale_pos_weight=pos_weight,
                         eval_metric="logloss")


def _mlp_reg():
    return make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(128, 64), max_iter=300,
                                                        early_stopping=True, random_state=SEED))


def _mlp_clf():
    return make_pipeline(StandardScaler(), MLPClassifier(hidden_layer_sizes=(128, 64), max_iter=300,
                                                         early_stopping=True, random_state=SEED))


def _reg_metrics(y, p):
    return {"MAE": float(mean_absolute_error(y, p)), "RMSE": float(np.sqrt(mean_squared_error(y, p))),
            "R2": float(r2_score(y, p))}


def _clf_metrics(y, prob):
    pred = (prob >= 0.5).astype(int)
    unsafe = int(((pred == 1) & (y == 0)).sum())
    return {"accuracy": float(accuracy_score(y, pred)), "precision": float(precision_score(y, pred, zero_division=0)),
            "recall": float(recall_score(y, pred, zero_division=0)), "f1": float(f1_score(y, pred, zero_division=0)),
            "roc_auc": float(roc_auc_score(y, prob)) if len(np.unique(y)) > 1 else None,
            "unsafe_predictions": unsafe,
            "unsafe_rate_of_predicted_feasible": float(unsafe / max(1, pred.sum()))}


def _ranking_metrics(test: pd.DataFrame, s_pred: np.ndarray, p_feas: np.ndarray, k: int) -> dict:
    """Per switching decision: does the AC-best feasible action appear in the ML Top-K?"""
    df = test.assign(s_pred=s_pred, p_feas=p_feas)
    df = df[df.phase == "switch"]
    top1 = topk = n = 0
    for _, grp in df.groupby(["scenario", "decision"]):
        feas = grp[grp.y_feasible == 1]
        if feas.empty or len(grp) < 2:
            continue
        n += 1
        best = feas.y_S.idxmax()
        key = np.where(grp.p_feas >= 0.5, grp.s_pred, grp.s_pred - 1.0)
        order = grp.index[np.argsort(-key, kind="stable")]
        top1 += int(order[0] == best)
        topk += int(best in set(order[:k]))
    return {"decisions": n, "top1_agreement": top1 / max(n, 1), f"best_in_top{k}": topk / max(n, 1)}


def _measure_ac_ms(reps: int = 30) -> float:
    """Measured cost of one candidate evaluation (network copy + AC power flow)."""
    import copy

    from backend.networks.pglib import load_network
    from backend.simulation.powerflow import run_ac

    net = load_network()
    t = time.perf_counter()
    for _ in range(reps):
        probe = copy.deepcopy(net)
        run_ac(probe)
    return 1000 * (time.perf_counter() - t) / reps


def train(dataset_path=DATASET_PATH) -> dict:
    t0 = time.time()
    df = pd.read_csv(dataset_path)
    X = df[FEATURE_NAMES].values
    groups = df.scenario.values
    tr, te = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED).split(X, groups=groups))
    train_df, test_df = df.iloc[tr], df.iloc[te]
    Xtr, Xte = X[tr], X[te]

    out = {"dataset": {"samples": len(df), "scenarios": int(df.scenario.nunique()),
                       "train_samples": len(tr), "test_samples": len(te),
                       "train_scenarios": int(train_df.scenario.nunique()), "test_scenarios": int(test_df.scenario.nunique()),
                       "feasible_rate": float(df.y_feasible.mean()), "features": len(FEATURE_NAMES),
                       "split": "GroupShuffleSplit by scenario, 80/20"},
           "regression": {}, "classification": {}}
    models = {}
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)

    for target, label in REG_TARGETS.items():
        ytr, yte = train_df[target].values, test_df[target].values
        xgb = _xgb_reg().fit(Xtr, ytr)
        mlp = _mlp_reg().fit(Xtr, ytr)
        out["regression"][target] = {"label": label, "xgboost": _reg_metrics(yte, xgb.predict(Xte)),
                                     "mlp": _reg_metrics(yte, mlp.predict(Xte))}
        models[f"xgb_{target}"] = xgb
        models[f"mlp_{target}"] = mlp

    ytr, yte = train_df.y_feasible.values, test_df.y_feasible.values
    pos_weight = float((ytr == 0).sum() / max(1, (ytr == 1).sum()))
    xgb_c = _xgb_clf(pos_weight).fit(Xtr, ytr)
    mlp_c = _mlp_clf().fit(Xtr, ytr)
    p_xgb, p_mlp = xgb_c.predict_proba(Xte)[:, 1], mlp_c.predict_proba(Xte)[:, 1]
    out["classification"]["y_feasible"] = {"label": "physics-gate feasibility", "xgboost": _clf_metrics(yte, p_xgb),
                                           "mlp": _clf_metrics(yte, p_mlp)}
    models["xgb_feasible"], models["mlp_feasible"] = xgb_c, mlp_c

    out["ranking"] = {
        "xgboost": _ranking_metrics(test_df, models["xgb_y_S"].predict(Xte), p_xgb, config.TOP_K),
        "mlp": _ranking_metrics(test_df, models["mlp_y_S"].predict(Xte), p_mlp, config.TOP_K),
    }

    batch = Xte[:50]
    for name, reg, clf in (("xgboost", models["xgb_y_S"], xgb_c), ("mlp", models["mlp_y_S"], mlp_c)):
        reps = 50
        t = time.perf_counter()
        for _ in range(reps):
            reg.predict(batch)
            clf.predict_proba(batch)
        out.setdefault("latency", {})[name] = {"ms_per_50_candidates": 1000 * (time.perf_counter() - t) / reps}
    out["latency"]["reference_ac_power_flow_ms_per_candidate"] = _measure_ac_ms()

    imp = models["xgb_y_S"].feature_importances_
    out["feature_importance_S"] = [{"feature": FEATURE_NAMES[i], "importance": float(imp[i])}
                                   for i in np.argsort(-imp)[:12]]
    for name in ("xgb_y_S", "xgb_y_dL_mw", "xgb_y_vmin_pu", "xgb_y_max_loading_pct", "xgb_feasible"):
        models[name].save_model(str(config.MODEL_DIR / f"{name}.json"))
    joblib.dump({k: v for k, v in models.items() if k.startswith("mlp_")}, config.MODEL_DIR / "mlp_models.joblib")
    out["feature_names"] = FEATURE_NAMES
    out["train_time_s"] = round(time.time() - t0, 1)
    (config.MODEL_DIR / "metrics.json").write_text(json.dumps(out, indent=2))
    return out
