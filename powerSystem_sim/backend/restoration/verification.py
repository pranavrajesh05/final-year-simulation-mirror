"""Architecture blocks 8-9: candidate scoring and the physics verification gate."""

from __future__ import annotations

import copy
import time

from backend import config
from backend.metrics.state import extract_state
from backend.restoration.actions import apply_action
from backend.simulation.emergency import _set_load_frac
from backend.simulation.emergency import emergency_control, redispatch
from backend.simulation.powerflow import run_ac

CRANKING_KINDS = {"reenergize_substation", "restart_gen", "restore_trafo", "close_line", "sync_islands"}
LIMIT_NAMES = {"voltage": "voltage limit", "thermal": "thermal limit", "gen_p": "generator P limit",
               "gen_q": "generator Q limit"}


def score(pre: dict, post: dict) -> dict:
    """S(a) = w1*L + w2*B + w3*T + w4*V - w5*O.

    L is priority-weighted: restoring a critical feeder scores higher than an
    equally sized normal feeder (weights in config.LOAD_PRIORITY_WEIGHT).
    """
    w = config.SCORE_WEIGHTS
    if not post["converged"]:
        return {"L": 0.0, "B": 0.0, "T": 0.0, "V": 0.0, "O": 0.0, "S": -1.0}
    L = max(0.0, post["weighted_served_mw"] - pre["weighted_served_mw"]) / pre["weighted_total_mw"]
    B = max(0, post["energized_buses"] - pre["energized_buses"]) / pre["total_buses"]
    T = max(0, pre["overloaded_branches"] - post["overloaded_branches"]) / max(1, pre["overloaded_branches"])
    V = max(0, pre["voltage_violations"] - post["voltage_violations"]) / pre["total_buses"]
    O = max(0, post["overloaded_branches"] - pre["overloaded_branches"])
    S = w["w1"] * L + w["w2"] * B + w["w3"] * T + w["w4"] * V - w["w5"] * O
    return {"L": round(L, 6), "B": round(B, 6), "T": round(T, 6), "V": round(V, 6), "O": O, "S": round(S, 6)}


def action_tier(net, action: dict) -> int:
    """Restoration tier used by every policy: critical customers first.

    0 = the action directly picks up a load of priority >= CRITICAL_PRIORITY
    1 = everything else
    Within a tier candidates are ordered by S(a). This mirrors utility practice
    (priority customers before bulk load) and is part of the objective, not of a
    particular ranking policy.
    """
    if action["kind"] == "reconnect_load":
        if float(net.load.at[int(action["element_id"]), "priority"]) >= config.CRITICAL_PRIORITY:
            return 0
    return 1


def gate(pre: dict, post: dict, curtail_allowance_mw: float = 0.0) -> list[str]:
    """Return rejection reasons (empty list = accepted).

    Absolute limits are required unless the pre-action state already violated
    the same limit on the same element; then the action must not worsen it.
    Connectivity: no previously energized bus or served MW may be lost.
    """
    if not post["converged"]:
        return ["AC power flow did not converge"]
    reasons = []
    pv, qv = pre["violations"], post["violations"]
    for cat, label in LIMIT_NAMES.items():
        for elem, mag in qv[cat].items():
            before = pv.get(cat, {}).get(elem)
            if before is None or mag > before + 1e-4:
                unit = {"voltage": "pu", "thermal": "%", "gen_p": "MW", "gen_q": "Mvar"}[cat]
                reasons.append(f"{label} violated at {elem} (by {mag:.3f} {unit})")
    if post["energized_buses"] < pre["energized_buses"]:
        reasons.append(f"unintended de-energization ({pre['energized_buses']} -> {post['energized_buses']} buses)")
    if post["served_mw"] < pre["served_mw"] - config.SERVED_TOL_MW - curtail_allowance_mw:
        reasons.append(f"served load would drop ({pre['served_mw']:.1f} -> {post['served_mw']:.1f} MW)")
    return reasons


class Evaluator:
    """Runs AC evaluations and verifications; counts solver calls and time."""

    def __init__(self, recorder=None):
        self.ac_solves = 0
        self.opf_solves = 0
        self.redispatch_attempts = 0
        self.ac_time_s = 0.0
        self.recorder = recorder
        self.context = {}

    def evaluate(self, net, book, action, pre) -> dict:
        t = time.perf_counter()
        probe = copy.deepcopy(net)
        apply_action(probe, book, action, cold=True)
        converged = run_ac(probe)
        post = extract_state(probe, converged)
        self.ac_solves += 1
        self.ac_time_s += time.perf_counter() - t
        result = {"action": action, "net": probe, "post": post, "score": score(pre, post),
                  "reasons": gate(pre, post), "redispatched": False}
        if self.recorder is not None:
            self.recorder(net, book, action, pre, result, dict(self.context))
        return result

    def settle(self, res, action, pre) -> dict:
        """After the cold-load check passes, commit the settled (nominal) demand."""
        if action["kind"] != "reconnect_load":
            return res
        probe = res["net"]
        _set_load_frac(probe, int(action["element_id"]), min(1.0, float(action.get("target_frac", 1.0))))
        t = time.perf_counter()
        ok = run_ac(probe)
        self.ac_solves += 1
        self.ac_time_s += time.perf_counter() - t
        post = extract_state(probe, ok)
        reasons = gate(pre, post)
        if reasons:
            return {**res, "post": post, "reasons": reasons, "accepted": False}
        return {**res, "post": post, "score": score(pre, post), "cold_checked": True}

    def verify(self, net, book, action, pre, evaluation=None, allow_redispatch: bool = True) -> dict:
        ev = evaluation or self.evaluate(net, book, action, pre)
        if not ev["reasons"]:
            return self.settle({**ev, "accepted": True}, action, pre)
        fixable = all(not r.startswith(("AC power flow", "unintended", "served load")) for r in ev["reasons"])
        if config.REDISPATCH_ON_GATE_FAIL and fixable and allow_redispatch:
            self.redispatch_attempts += 1
            t = time.perf_counter()
            probe = copy.deepcopy(ev["net"])
            ok = redispatch(probe)
            self.opf_solves += 1
            self.ac_solves += 1
            self.ac_time_s += time.perf_counter() - t
            if ok:
                post = extract_state(probe, ok)
                reasons = gate(pre, post)
                if not reasons:
                    return self.settle({"action": action, "net": probe, "post": post,
                                        "score": score(pre, post), "reasons": [], "redispatched": True,
                                        "accepted": True, "initial_reasons": ev["reasons"]}, action, pre)
            if action["kind"] in CRANKING_KINDS and config.CRANKING_CURTAIL_MAX_MW > 0:
                res = self._with_curtailment(ev, action, pre)
                if res is not None:
                    return res
        return {**ev, "accepted": False}

    def _with_curtailment(self, ev, action, pre):
        """Energizing a cranking path may need a small, AC-verified load curtailment
        (bounded by CRANKING_CURTAIL_MAX_MW) when every unit is at its limit."""
        t = time.perf_counter()
        probe = copy.deepcopy(ev["net"])
        result = emergency_control(probe)
        self.opf_solves += 1
        self.ac_solves += 2
        self.ac_time_s += time.perf_counter() - t
        if not result["verified"] or result["shed_mw"] > config.CRANKING_CURTAIL_MAX_MW:
            return None
        post = extract_state(probe, run_ac(probe))
        self.ac_solves += 1
        reasons = gate(pre, post, curtail_allowance_mw=config.CRANKING_CURTAIL_MAX_MW)
        if reasons:
            return None
        return self.settle({"action": action, "net": probe, "post": post, "score": score(pre, post),
                            "reasons": [], "redispatched": True, "accepted": True,
                            "initial_reasons": ev["reasons"], "curtailed_mw": result["shed_mw"]}, action, pre)
