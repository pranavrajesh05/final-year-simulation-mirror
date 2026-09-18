"""Architecture block 10: event-driven sequential restoration.

Loop (simulated clock t, hours):
  1. repairs whose crews finished by t become 'repaired' (available for switching)
  2. free crews are dispatched to damaged components in policy order
  3. switching candidates are generated (block 6), ranked (7-8) and verified in
     rank order with AC power flow (9); the first accepted action is committed
     and the clock advances by its duration
  4. if nothing can be switched, the clock jumps to the next repair completion
Stops when everything is restored, or no feasible action remains and no repair
is pending.
"""

from __future__ import annotations

import copy
import random
import time

from backend import config
from backend.metrics.state import extract_state, public
from backend.restoration.actions import (commit_book, fully_restored, outstanding, repair_candidates,
                                         switching_candidates, unrepairable)
from backend.restoration.policies import make_policy
from backend.restoration.verification import Evaluator
from backend.simulation.powerflow import run_ac
from backend.topology.layout import status_snapshot

REDISPATCH_BUDGET = 2  # corrective OPF attempts per decision (first pass)
SECOND_PASS_REDISPATCH = 6  # extra attempts before the clock advances to the next repair


def run_restoration(damage: dict, policy_name: str, surrogate=None, recorder=None, seed: int | None = None,
                    with_snapshots: bool = True) -> dict:
    wall = time.perf_counter()
    net = copy.deepcopy(damage["net"])
    book = copy.deepcopy(damage["book"])
    rng = random.Random(config.RANDOM_SEED if seed is None else seed)
    policy = make_policy(policy_name, rng, surrogate, config.TOP_K)
    evaluator = Evaluator(recorder)

    pre = extract_state(net, run_ac(net))
    initial = pre
    t = 0.0
    crews_free_at = [0.0] * config.REPAIR_CREWS
    pending: list[dict] = []
    steps, dispatches, repairs_done = [], [], []
    last_rejected: list[dict] = []
    curve = [{"t_h": 0.0, "served_mw": pre["served_mw"], "energized_buses": pre["energized_buses"],
              "critical_served_mw": pre["critical_served_mw"]}]
    ml_time_s = 0.0
    topk_hits = 0
    stop_reason = "max steps reached"

    for _ in range(config.MAX_RESTORATION_STEPS * 3):
        for p in [p for p in pending if p["finish_h"] <= t + 1e-9]:
            book[p["key"]]["state"] = "repaired"
            book[p["key"]]["repaired_at_h"] = round(p["finish_h"], 3)
            repairs_done.append(p)
            pending.remove(p)

        free = [i for i, f in enumerate(crews_free_at) if f <= t + 1e-9]
        repairs = repair_candidates(net, book)
        if free and repairs:
            t_rank = time.perf_counter()
            evaluator.context = {"decision": len(steps), "phase": "repair"}
            ordered, value = policy.rank_repairs(net, book, pre, repairs, evaluator)
            ml_time_s += (time.perf_counter() - t_rank) if policy.uses_ml else 0.0
            for crew, rep in zip(free, ordered):
                finish = t + rep["duration_h"]
                crews_free_at[crew] = finish
                book[rep["key"]]["state"] = "under_repair"
                entry = {"key": rep["key"], "label": rep["label"], "crew": crew + 1, "start_h": round(t, 3),
                         "finish_h": finish, "repair_h": rep["duration_h"],
                         "value_estimate": round(float(value.get(rep["id"], 0.0)), 6) if value else None}
                pending.append(entry)
                dispatches.append({**entry, "finish_h": round(finish, 3)})

        if len(steps) >= config.MAX_RESTORATION_STEPS:
            break

        cands, filtered = switching_candidates(net, book)
        accepted, rejected, preds = None, [], {}
        rank_at = None
        if cands:
            t_rank = time.perf_counter()
            evaluator.context = {"decision": len(steps), "phase": "switch"}
            ordered, evals, preds = policy.rank_switching(net, book, pre, cands, evaluator)
            if policy.uses_ml:
                ml_time_s += time.perf_counter() - t_rank
            budget_start = evaluator.redispatch_attempts
            for rank, cand in enumerate(ordered):
                allow = evaluator.redispatch_attempts - budget_start < REDISPATCH_BUDGET
                res = evaluator.verify(net, book, cand, pre, evals.get(cand["id"]), allow_redispatch=allow)
                if res["accepted"]:
                    accepted, rank_at = res, rank
                    break
                rejected.append({"id": cand["id"], "label": cand["label"], "rank": rank + 1,
                                 "reasons": res["reasons"][:3],
                                 "predicted": _pred(preds.get(cand["id"])), "_cand": cand, "_eval": res})
            if accepted is None:
                # Second pass: before waiting for repairs, retry fixable rejections with corrective
                # redispatch so no policy stalls only because of the per-decision redispatch budget.
                retries = 0
                for rej in rejected:
                    if retries >= SECOND_PASS_REDISPATCH or rej["_eval"].get("redispatched"):
                        continue
                    if any(r.startswith(("AC power flow", "unintended", "served load")) for r in rej["reasons"]):
                        continue
                    retries += 1
                    res = evaluator.verify(net, book, rej["_cand"], pre, rej["_eval"], allow_redispatch=True)
                    if res["accepted"]:
                        accepted, rank_at = res, rej["rank"] - 1
                        rejected = [r for r in rejected if r["rank"] < rej["rank"]]
                        break
            for r in rejected:
                r.pop("_cand", None)
                r.pop("_eval", None)

        if accepted:
            act = accepted["action"]
            t_start, t = t, t + act["duration_h"]
            net = accepted["net"]
            commit_book(net, book, act, t, len(steps) + 1)
            post = accepted["post"]
            if rank_at is not None and rank_at < config.TOP_K:
                topk_hits += 1
            steps.append(_step_record(len(steps) + 1, t_start, t, act, accepted, pre, post, cands, filtered,
                                      rejected, rank_at, preds.get(act["id"]), policy, net, with_snapshots))
            curve.append({"t_h": round(t, 3), "served_mw": post["served_mw"],
                          "energized_buses": post["energized_buses"],
                          "critical_served_mw": post["critical_served_mw"]})
            pre = post
            continue

        last_rejected = rejected
        if pending:
            t = min(p["finish_h"] for p in pending)
            continue
        if fully_restored(net, book):
            stop_reason = "fully restored"
        else:
            parts = []
            if unrepairable(book):
                names = ", ".join(e["name"] for e in unrepairable(book))
                parts.append(f"{names} cannot be repaired within the horizon")
            blocked = _blocking(last_rejected)
            if blocked:
                parts.append("remaining load" + blocked.replace(" (remaining load", "").rstrip(")"))
            stop_reason = "restored as far as possible; " + "; ".join(parts) if parts else "no further action remains"
        break

    final = pre
    wall_s = time.perf_counter() - wall
    return {
        "_net": net, "_book": book,
        "policy": policy_name,
        "scenario_id": damage["scenario"].get("id"),
        "initial_state": public(initial),
        "final_state": public(final),
        "steps": steps,
        "dispatches": dispatches,
        "curve": curve,
        "stop_reason": stop_reason,
        "outstanding": {"components": [e["key"] for e in outstanding(net, book)["components"]],
                        "shed_loads": outstanding(net, book)["shed_loads"],
                        "unrepairable": [{"key": e["key"], "name": e["name"], "note": e.get("note")}
                                         for e in unrepairable(book)]},
        "components": sorted(book.values(), key=lambda e: e["key"]),
        "compute": {
            "wall_time_s": round(wall_s, 3), "ac_solves": evaluator.ac_solves,
            "opf_solves": evaluator.opf_solves, "ac_time_s": round(evaluator.ac_time_s, 3),
            "ml_time_s": round(ml_time_s, 4), "top_k": config.TOP_K,
            "accepted_within_top_k": topk_hits, "decisions": len(steps),
        },
        "kpis": kpis(curve, final["total_load_mw"], initial, final, steps),
    }


def _blocking(rejected: list[dict]) -> str:
    """Summarize why the remaining candidates could not be accepted."""
    causes = []
    for r in rejected:
        for reason in r["reasons"]:
            if reason.startswith("voltage"):
                causes.append("voltage limits")
            elif reason.startswith("thermal"):
                causes.append("branch thermal limits")
            elif reason.startswith("generator"):
                causes.append("generation capacity")
            elif reason.startswith("AC power flow"):
                causes.append("power-flow divergence")
    if not causes:
        return ""
    ranked = sorted(set(causes), key=causes.count, reverse=True)
    return f" limited by {', '.join(ranked[:2])}"


def _pred(p):
    if not p:
        return None
    return {k: round(float(v), 4) for k, v in p.items()}


def _step_record(n, t_start, t_end, act, res, pre, post, cands, filtered, rejected, rank, pred, policy, net, snap):
    s = res["score"]
    d_mw = post["served_mw"] - pre["served_mw"]
    d_bus = post["energized_buses"] - pre["energized_buses"]
    parts = [f"{act['label']}"]
    effects = []
    if abs(d_mw) >= 0.05:
        effects.append(f"{d_mw:+.1f} MW served")
    if d_bus:
        effects.append(f"{d_bus:+d} buses energized")
    if s["T"] > 0:
        effects.append("relieves overloads")
    if s["V"] > 0:
        effects.append("improves voltage profile")
    why = (f"ranked #{rank + 1} of {len(cands)} candidates by {policy.name}"
           + (f"; {len(rejected)} higher-ranked candidate(s) rejected by the physics gate" if rejected else ""))
    check = (f"AC power flow converged; Vmin {post['vmin_pu']} pu, max loading {post['max_line_loading_pct']}%;"
             f" all voltage, thermal and generator limits satisfied"
             + (f" after corrective redispatch with {res['curtailed_mw']:.1f} MW temporary load curtailment"
                if res.get("curtailed_mw") else (" after corrective generator redispatch (OPF)" if res["redispatched"] else "")))
    rationale = f"{parts[0]}: " + (", ".join(effects) if effects else "restores network topology") + f". Why: {why}. Verified: {check}."
    return {
        "step": n, "t_start_h": round(t_start, 3), "t_end_h": round(t_end, 3),
        "action": {k: act[k] for k in ("id", "kind", "element_type", "element_id", "key", "label", "duration_h")},
        "rank": rank + 1, "n_candidates": len(cands), "n_filtered": len(filtered),
        "filtered": filtered[:12], "rejected": rejected[:8], "n_rejected": len(rejected),
        "score": s, "predicted": _pred(pred), "redispatched": res["redispatched"],
        "curtailed_mw": res.get("curtailed_mw", 0.0),
        "delta": {"served_mw": round(d_mw, 2), "energized_buses": d_bus},
        "state": public(post), "rationale": rationale,
        "snapshot": status_snapshot(net) if snap else None,
    }


def served_at(curve, t, field="served_mw"):
    val = curve[0][field]
    for p in curve:
        if p["t_h"] <= t + 1e-9:
            val = p[field]
    return val


def energy_not_served(curve, total_mw, horizon_h):
    ens, pts = 0.0, curve + [{"t_h": max(horizon_h, curve[-1]["t_h"]), "served_mw": curve[-1]["served_mw"]}]
    for a, b in zip(pts[:-1], pts[1:]):
        if a["t_h"] >= horizon_h:
            break
        dt = min(b["t_h"], horizon_h) - a["t_h"]
        ens += max(0.0, total_mw - a["served_mw"]) * max(dt, 0.0)
    return ens


def kpis(curve, total_mw, initial, final, steps, horizon_h=None):
    end = curve[-1]["t_h"]
    horizon = horizon_h if horizon_h is not None else end

    def time_to(pct):
        for p in curve:
            if p["served_mw"] >= total_mw * pct / 100 - 1e-6:
                return round(p["t_h"], 3)
        return None

    checkpoints = {}
    for hours in config.KPI_TIME_POINTS_H:
        checkpoints[f"served_pct_at_{hours}h"] = round(100.0 * served_at(curve, hours) / total_mw, 2)
        if final.get("critical_total_mw"):
            checkpoints[f"critical_served_pct_at_{hours}h"] = round(
                100.0 * served_at(curve, hours, "critical_served_mw") / final["critical_total_mw"], 2)

    return {
        "initial_served_pct": initial["load_served_pct"], "final_served_pct": final["load_served_pct"],
        "unserved_at_end_mw": round(final["total_load_mw"] - final["served_mw"], 2),
        "critical_served_pct": final.get("critical_served_pct"),
        "critical_total_mw": final.get("critical_total_mw"),
        **checkpoints,
        "load_restored_mw": round(final["served_mw"] - initial["served_mw"], 2),
        "final_energized_buses": final["energized_buses"], "total_buses": final["total_buses"],
        "final_losses_mw": final["losses_mw"], "final_voltage_violations": final["voltage_violations"],
        "restoration_steps": len(steps), "duration_h": round(end, 3),
        "ens_mwh": round(energy_not_served(curve, total_mw, horizon), 2), "ens_horizon_h": round(horizon, 3),
        "time_to_90pct_h": time_to(90), "time_to_95pct_h": time_to(95), "time_to_99pct_h": time_to(99),
        "redispatch_steps": sum(1 for s in steps if s["redispatched"]),
        "rejections": sum(s["n_rejected"] for s in steps),
    }
