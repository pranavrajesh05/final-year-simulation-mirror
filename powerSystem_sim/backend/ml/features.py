"""Architecture block 7 input features X = [grid state, candidate action, location, topology, flood].

All features are computable before simulating the candidate, so the surrogate
can screen candidates without an AC power flow.
"""

from __future__ import annotations

import networkx as nx
import numpy as np

from backend import config
from backend.restoration.actions import cold_factor, island_headroom_mw
from backend.simulation.contingency import RISK_LEVELS
from backend.topology.graph import build_graph, energized_buses, full_graph, hop_distance_to_generation

KINDS = ["close_line", "restore_trafo", "sync_islands", "reenergize_substation", "restart_gen",
         "reconnect_load"]
ETYPES = ["line", "trafo", "gen", "load", "bus"]

GLOBAL = ["served_pct", "energized_bus_pct", "vmin_pu", "vmax_pu", "max_line_loading_pct", "islands",
          "band_voltage_violations", "overloaded_branches", "online_capacity_mw", "headroom_mw",
          "out_components", "shed_load_mw"]
LOCAL = ["term_a_energized", "term_b_energized", "vm_a", "vm_b", "hop_a", "hop_b", "deg_a", "deg_b",
         "rating_mw", "healthy_flow_mw", "added_load_mw", "dark_load_behind_mw", "sync_flag",
         "local_max_loading_pct", "gen_max_p_mw", "black_start", "duration_h", "flood_risk", "flood_depth_m",
         "load_priority", "critical_flag", "island_headroom_mw", "cold_load_mw", "headroom_margin_mw"]
FEATURE_NAMES = GLOBAL + [f"kind_{k}" for k in KINDS] + [f"etype_{e}" for e in ETYPES] + LOCAL


class _Context:
    def __init__(self, net, book, pre):
        self.live = energized_buses(net)
        self.g = build_graph(net)
        self.full = full_graph(net)
        self.hops = hop_distance_to_generation(net)
        self.comp = {}
        for i, c in enumerate(nx.connected_components(self.g)):
            for b in c:
                self.comp[b] = (i, c)
        load_mw = net.load.p_mw.where(net.load.in_service, 0.0)
        self.bus_load = load_mw.groupby(net.load.bus).sum().to_dict()
        gen_live = net.gen.in_service & net.gen.bus.isin(self.live)
        cap = float(net.gen.loc[gen_live, "max_p_mw"].sum())
        gen_mw = pre.get("generation_mw") or 0.0
        out = sum(1 for e in book.values() if e["state"] in ("damaged", "under_repair", "repaired", "tripped"))
        shed = float(((1 - net.load.served_frac) * net.load.p_nominal).sum())
        self.global_vec = [
            pre["load_served_pct"], pre["energized_bus_pct"], pre["vmin_pu"] or 0.0, pre["vmax_pu"] or 0.0,
            pre["max_line_loading_pct"] or 0.0, pre["islands"], pre["voltage_violations"],
            pre["overloaded_branches"], cap, cap - gen_mw, out, shed,
        ]
        self.loading = {}
        for et, res, cols in (("line", net.res_line, ("from_bus", "to_bus")), ("trafo", net.res_trafo, ("hv_bus", "lv_bus"))):
            if len(res):
                for idx, val in res.loading_percent.dropna().items():
                    for c in cols:
                        b = int(net[et].at[idx, c])
                        self.loading[b] = max(self.loading.get(b, 0.0), float(val))

    def dark_load(self, bus):
        if bus in self.live:
            return 0.0
        if bus not in self.comp:
            return float(self.bus_load.get(bus, 0.0))
        return float(sum(self.bus_load.get(b, 0.0) for b in self.comp[bus][1]))


def _vm(net, bus, live):
    if bus in live and "res_bus" in net:
        v = net.res_bus.at[bus, "vm_pu"]
        return float(v) if np.isfinite(v) else 0.0
    return 0.0


def candidate_features(net, book, pre, cands, ctx: _Context | None = None) -> np.ndarray:
    ctx = ctx or _Context(net, book, pre)
    rows = []
    for c in cands:
        kind, et, eid = c["kind"], c["element_type"], int(c["element_id"])
        if et == "line":
            a, b = int(net.line.at[eid, "from_bus"]), int(net.line.at[eid, "to_bus"])
            rating = float(net.line.at[eid, "rate_mva"])
            flow = float(net["healthy_line_p_mw"].get(eid, 0.0))
        elif et == "trafo":
            a, b = int(net.trafo.at[eid, "hv_bus"]), int(net.trafo.at[eid, "lv_bus"])
            rating = float(net.trafo.at[eid, "rate_mva"])
            flow = float(net["healthy_trafo_p_mw"].get(eid, 0.0))
        elif et == "gen":
            a = b = int(net.gen.at[eid, "bus"])
            rating, flow = float(net.gen.at[eid, "max_p_mw"]), 0.0
        elif et == "load":
            a = b = int(net.load.at[eid, "bus"])
            rating, flow = float(net.load.at[eid, "p_nominal"]), 0.0
        else:
            a = b = eid
            rating, flow = float(net.load.loc[net.load.bus == eid, "p_nominal"].sum()), 0.0

        added = 0.0
        if et == "load":
            added = (float(c.get("target_frac", 1.0)) - float(net.load.at[eid, "served_frac"])) * float(net.load.at[eid, "p_nominal"])
        dark = 0.0
        if et in ("line", "trafo"):
            dark = ctx.dark_load(a) + ctx.dark_load(b)
        elif et == "bus":
            dark = float(net.load.loc[net.load.bus == eid, "p_nominal"].sum())
        entry = book.get(c["key"], {})
        gen_p = float(net.gen.at[eid, "max_p_mw"]) if et == "gen" else 0.0
        black = float(bool(net.gen.at[eid, "black_start"])) if et == "gen" else 0.0
        row = list(ctx.global_vec)
        row += [1.0 if kind == k else 0.0 for k in KINDS]
        row += [1.0 if et == e else 0.0 for e in ETYPES]
        priority = float(net.load.at[eid, "priority"]) if et == "load" else 0.0
        headroom = island_headroom_mw(net, a, ctx.g) if a in ctx.live else 0.0
        cold_mw = added * (cold_factor(net, eid) if et == "load" else 1.0)
        row += [
            float(a in ctx.live), float(b in ctx.live), _vm(net, a, ctx.live), _vm(net, b, ctx.live),
            min(ctx.hops.get(a, 99), 20), min(ctx.hops.get(b, 99), 20),
            ctx.full.degree(a) if a in ctx.full else 0, ctx.full.degree(b) if b in ctx.full else 0,
            rating, flow, added, dark, float(kind == "sync_islands"),
            max(ctx.loading.get(a, 0.0), ctx.loading.get(b, 0.0)), gen_p, black, float(c["duration_h"]),
            float(RISK_LEVELS.get(entry.get("risk") or "", 0)), float(entry.get("flood_depth_m") or 0.0),
            priority, float(priority >= config.CRITICAL_PRIORITY), headroom, cold_mw, headroom - cold_mw,
        ]
        rows.append(row)
    return np.asarray(rows, dtype=float).reshape(len(cands), len(FEATURE_NAMES))


def targets(pre: dict, result: dict) -> dict:
    post = result["post"]
    return {
        "y_S": result["score"]["S"],
        "y_dL_mw": (post["served_mw"] - pre["served_mw"]) if post["converged"] else -pre["served_mw"],
        "y_vmin_pu": post["vmin_pu"] or 0.0,
        "y_max_loading_pct": post["max_line_loading_pct"] or 0.0,
        "y_feasible": int(not result["reasons"]),
    }
