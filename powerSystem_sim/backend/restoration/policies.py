"""Candidate ranking policies (architecture blocks 7-8).

All policies hand an ordered list to the same verification gate (block 9);
they differ only in how candidates are ordered:
  hybrid_ml     ML surrogate predicts S(a) and feasibility; AC verifies in rank order (Top-K)
  ac_only       every candidate simulated with AC power flow, ranked by S(a)
  priority_pjm  industry rule order (black-start units, cranking paths, then load by priority)

All policies restore critical customers first (see verification.action_tier);
they differ only in how they order the remaining candidates.
"""

from __future__ import annotations

import copy

from backend.restoration.actions import switching_candidates
from backend.restoration.verification import action_tier

KIND_ORDER = ["restart_gen", "reenergize_substation", "restore_trafo", "close_line", "sync_islands",
              "reconnect_load"]
REPAIR_TYPE_ORDER = {"gen": 0, "bus": 1, "trafo": 2, "line": 3, "load": 4}


def _structural_value(net, element_type, element_id) -> float:
    if element_type == "gen":
        return float(net.gen.at[element_id, "max_p_nominal"])
    if element_type == "line":
        return float(net["healthy_line_p_mw"].get(element_id, 0.0))
    if element_type == "trafo":
        return float(net["healthy_trafo_p_mw"].get(element_id, 0.0))
    if element_type == "bus":
        return float(net.load.loc[net.load.bus == element_id, "p_nominal"].sum()) + 1.0
    if element_type == "load":
        return float(net.load.at[element_id, "p_nominal"])
    return 0.0


def energizing_action_after_repair(net, book, entry) -> dict | None:
    tmp = dict(book)
    tmp[entry["key"]] = {**entry, "state": "repaired"}
    cands, _ = switching_candidates(net, tmp)
    return next((c for c in cands if c["key"] == entry["key"]), None)


class Policy:
    name = "base"
    uses_ml = False

    def __init__(self, rng=None, surrogate=None, top_k=5):
        self.rng = rng
        self.surrogate = surrogate
        self.top_k = top_k

    def rank_switching(self, net, book, pre, cands, evaluator):
        return list(cands), {}, {}

    def rank_repairs(self, net, book, pre, repairs, evaluator):
        return sorted(repairs, key=lambda r: (REPAIR_TYPE_ORDER.get(r["element_type"], 9), r["element_id"])), {}


class ACOnly(Policy):
    name = "ac_only"

    def rank_switching(self, net, book, pre, cands, evaluator):
        evals = {c["id"]: evaluator.evaluate(net, book, c, pre) for c in cands}
        ordered = sorted(cands, key=lambda c: (action_tier(net, c), -evals[c["id"]]["score"]["S"],
                                               c["duration_h"], c["id"]))
        return ordered, evals, {}

    def rank_repairs(self, net, book, pre, repairs, evaluator):
        value = {}
        for r in repairs:
            act = energizing_action_after_repair(net, book, book[r["key"]])
            s = evaluator.evaluate(net, book, act, pre)["score"]["S"] if act else 0.0
            value[r["id"]] = s
        ordered = sorted(repairs, key=lambda r: (-value[r["id"]], -_structural_value(net, r["element_type"], r["element_id"]) / max(r["duration_h"], 1e-3), r["id"]))
        return ordered, value


class HybridML(Policy):
    name = "hybrid_ml"
    uses_ml = True

    def _rank_key(self, pred):
        return -(pred["S"] if pred["p_feasible"] >= 0.5 else pred["S"] - 1.0)

    def rank_switching(self, net, book, pre, cands, evaluator):
        preds = self.surrogate.predict(net, book, pre, cands)
        by_id = {c["id"]: p for c, p in zip(cands, preds)}
        ordered = sorted(cands, key=lambda c: (action_tier(net, c), self._rank_key(by_id[c["id"]]),
                                               c["duration_h"], c["id"]))
        return ordered, {}, by_id

    def rank_repairs(self, net, book, pre, repairs, evaluator):
        acts = [energizing_action_after_repair(net, book, book[r["key"]]) for r in repairs]
        live = [a for a in acts if a is not None]
        preds = dict(zip([a["id"] for a in live], self.surrogate.predict(net, book, pre, live))) if live else {}
        value = {r["id"]: (preds[a["id"]]["S"] if a is not None else 0.0) for r, a in zip(repairs, acts)}
        ordered = sorted(repairs, key=lambda r: (-value[r["id"]], -_structural_value(net, r["element_type"], r["element_id"]) / max(r["duration_h"], 1e-3), r["id"]))
        return ordered, value


class PriorityPJM(Policy):
    name = "priority_pjm"

    def rank_switching(self, net, book, pre, cands, evaluator):
        def k(c):
            et, eid = c["element_type"], c["element_id"]
            tier = action_tier(net, c)
            if c["kind"] == "restart_gen":
                return (tier, 0 if net.gen.at[eid, "black_start"] else 1, -float(net.gen.at[eid, "max_p_nominal"]), eid)
            if c["kind"] == "reenergize_substation":
                return (tier, 2, 0.0, eid)
            if c["kind"] in ("restore_trafo", "sync_islands", "close_line"):
                return (tier, 3, -float(net[et].at[eid, "rate_mva"]), eid)
            return (tier, 4, -float(net.load.at[eid, "priority"]) * 1e6 - float(net.load.at[eid, "p_nominal"]), eid)
        return sorted(cands, key=k), {}, {}

    def rank_repairs(self, net, book, pre, repairs, evaluator):
        def k(r):
            et, eid = r["element_type"], r["element_id"]
            black = et == "gen" and bool(net.gen.at[eid, "black_start"])
            return (REPAIR_TYPE_ORDER.get(et, 9), 0 if black else 1, -_structural_value(net, et, eid), eid)
        return sorted(repairs, key=k), {}


POLICIES = {cls.name: cls for cls in (HybridML, ACOnly, PriorityPJM)}


def make_policy(name, rng, surrogate=None, top_k=5):
    if name not in POLICIES:
        raise KeyError(f"Unknown policy '{name}'. Available: {list(POLICIES)}")
    if POLICIES[name].uses_ml and surrogate is None:
        raise RuntimeError("hybrid_ml requires a trained surrogate (run scripts/train_surrogate.py)")
    return POLICIES[name](rng=rng, surrogate=surrogate, top_k=top_k)
