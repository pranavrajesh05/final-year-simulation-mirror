"""Deterministic IEEE-57 line descriptors and proxy-pair candidate pools."""

from __future__ import annotations

import copy
from itertools import combinations

import networkx as nx
import numpy as np

from backend.metrics.state import extract_state
from backend.simulation.powerflow import run_ac


WEIGHTS = {"loading": 0.35, "betweenness": 0.30, "incident_load": 0.20, "n1_impact": 0.15}


def _normalize(values: dict[int, float]) -> dict[int, float]:
    if not values:
        return {}
    lo, hi = min(values.values()), max(values.values())
    if hi <= lo:
        return {key: 0.0 for key in values}
    return {key: (value - lo) / (hi - lo) for key, value in values.items()}


def line_criticality(net, with_n1: bool = True) -> list[dict]:
    """Return auditable descriptors; the score is used for stratification only."""
    graph = nx.Graph()
    graph.add_nodes_from(int(bus) for bus in net.bus.index)
    for row in net.line.itertuples():
        graph.add_edge(int(row.from_bus), int(row.to_bus))
    for row in net.trafo.itertuples():
        graph.add_edge(int(row.hv_bus), int(row.lv_bus))

    edge_bc = nx.edge_betweenness_centrality(graph, normalized=True)
    bridges = {tuple(sorted(edge)) for edge in nx.bridges(graph)}
    bus_load = net.load.groupby("bus")["p_nominal"].sum().to_dict()

    loading = {
        int(i): float(net.res_line.at[i, "loading_percent"] or 0.0)
        if np.isfinite(net.res_line.at[i, "loading_percent"]) else 0.0
        for i in net.line.index
    }
    betweenness = {}
    incident = {}
    bridge = {}
    for i, row in net.line.iterrows():
        idx = int(i)
        pair = tuple(sorted((int(row.from_bus), int(row.to_bus))))
        betweenness[idx] = float(edge_bc.get(pair, 0.0))
        incident[idx] = float(bus_load.get(int(row.from_bus), 0.0) + bus_load.get(int(row.to_bus), 0.0))
        bridge[idx] = pair in bridges

    healthy = extract_state(net, True)
    n1 = {}
    for i in net.line.index:
        idx = int(i)
        if not with_n1:
            n1[idx] = 0.0
            continue
        trial = copy.deepcopy(net)
        trial.line.at[i, "in_service"] = False
        converged = run_ac(trial)
        if not converged:
            n1[idx] = 1.0
            continue
        state = extract_state(trial, True)
        voltage_drop = max(0.0, float(healthy["vmin_pu"] or 0.0) - float(state["vmin_pu"] or 0.0))
        loading_rise = max(
            0.0,
            float(state["max_line_loading_pct"] or 0.0) - float(healthy["max_line_loading_pct"] or 0.0),
        ) / 100.0
        n1[idx] = voltage_drop * 10.0 + loading_rise

    normalized = {
        "loading": _normalize(loading),
        "betweenness": _normalize(betweenness),
        "incident_load": _normalize(incident),
        "n1_impact": _normalize(n1),
    }
    rows = []
    for i, line in net.line.iterrows():
        idx = int(i)
        score = sum(WEIGHTS[name] * normalized[name][idx] for name in WEIGHTS)
        rows.append({
            "id": idx,
            "name": str(line["name"]),
            "from_bus": int(line.from_bus),
            "to_bus": int(line.to_bus),
            "voltage_kv": float(net.bus.at[int(line.from_bus), "vn_kv"]),
            "rating_mva": float(line.rate_mva),
            "x_pu": round(_line_x_pu(net, i), 8),
            "baseline_loading_pct": round(loading[idx], 6),
            "edge_betweenness": round(betweenness[idx], 8),
            "incident_load_mw": round(incident[idx], 6),
            "bridge": bool(bridge[idx]),
            "n1_impact": round(n1[idx], 8),
            "criticality_score": round(score, 8),
        })

    ordered = sorted(rows, key=lambda row: (row["criticality_score"], row["id"]))
    count = len(ordered)
    for rank, row in enumerate(ordered):
        row["criticality_rank"] = rank + 1
        row["criticality_stratum"] = "low" if rank < count / 3 else "medium" if rank < 2 * count / 3 else "high"
    return sorted(ordered, key=lambda row: row["id"])


def _line_x_pu(net, idx) -> float:
    """Series reactance of a line in per unit on the network's own MVA base."""
    row = net.line.loc[idx]
    x_ohm = float(row.x_ohm_per_km) * float(row.length_km)
    vn_kv = float(net.bus.at[int(row.from_bus), "vn_kv"])
    z_base = (vn_kv ** 2) / float(net.sn_mva)
    return x_ohm / z_base if z_base else 0.0


def line_pair_candidates(catalog: list[dict]) -> list[dict]:
    """Prefer pairs that preserve the observed shared-corridor dependency."""
    by_pair: dict[tuple[int, int], list[int]] = {}
    by_id = {row["id"]: row for row in catalog}
    for row in catalog:
        buses = tuple(sorted((row["from_bus"], row["to_bus"])))
        by_pair.setdefault(buses, []).append(row["id"])

    pairs: dict[tuple[int, int], str] = {}
    for ids in by_pair.values():
        for left, right in combinations(sorted(ids), 2):
            pairs[(left, right)] = "parallel"
    for left, right in combinations(sorted(by_id), 2):
        a, b = by_id[left], by_id[right]
        if {a["from_bus"], a["to_bus"]} & {b["from_bus"], b["to_bus"]}:
            pairs.setdefault((left, right), "adjacent_shared_bus")

    output = []
    for (left, right), relation in pairs.items():
        rows = [by_id[left], by_id[right]]
        score = sum(row["criticality_score"] for row in rows) / 2
        output.append({
            "line_ids": [left, right],
            "relation": relation,
            "mean_criticality": score,
            "mean_x_pu": round(sum(row.get("x_pu", 0.0) for row in rows) / 2, 8),
            "line_descriptors": rows,
        })
    ordered = sorted(output, key=lambda row: (row["mean_criticality"], row["line_ids"]))
    count = len(ordered)
    for rank, row in enumerate(ordered):
        row["criticality_stratum"] = "low" if rank < count / 3 else "medium" if rank < 2 * count / 3 else "high"
    return ordered


def line_split_candidates(catalog: list[dict], base_line_count: int) -> list[dict]:
    """Double-circuit split candidates: each line, viewed as a parallel corridor.

    Splitting line k produces two parallel circuits of per-circuit reactance
    2*X_k with an unchanged pi-equivalent (see networks/double_circuit.py), so
    each line in the catalog is one candidate parallel corridor. The second
    circuit is appended to the line table, hence index `base_line_count`.
    """
    output = []
    for row in catalog:
        output.append({
            "line_ids": [int(row["id"]), int(base_line_count)],
            "split_line_id": int(row["id"]),
            "relation": "parallel",
            "mean_criticality": row["criticality_score"],
            "mean_x_pu": round(2.0 * row.get("x_pu", 0.0), 8),
            "criticality_stratum": row["criticality_stratum"],
            # One descriptor per circuit. Each carries half the corridor's
            # thermal rating and double its reactance, matching the split.
            "line_descriptors": [
                {**row,
                 "id": int(cid),
                 "name": f"{row['name']}_C{n}",
                 "rating_mva": round(float(row.get("rating_mva") or 0.0) / 2.0, 1),
                 "x_pu": round(2.0 * row.get("x_pu", 0.0), 8),
                 "circuit": n}
                for n, cid in enumerate((row["id"], base_line_count), start=1)
            ],
        })
    return sorted(output, key=lambda r: (r["mean_criticality"], r["line_ids"]))
