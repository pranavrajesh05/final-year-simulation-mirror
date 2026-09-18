"""Network layout: deterministic node positions + per-state status snapshots.

The backend is the source of truth: it computes positions once (on the intact
network, so nodes never jump between frames) and reports the electrical
status of every element for each simulated state. The UI only renders.
"""

from __future__ import annotations

import math
from functools import lru_cache

import networkx as nx
import pandas as pd

VIEW_WIDTH = 1000.0
VIEW_HEIGHT = 620.0
MARGIN = 45.0


def _graph(net) -> nx.Graph:
    g = nx.Graph()
    g.add_nodes_from(int(b) for b in net.bus.index)
    for row in net.line.loc[net.line.in_service].itertuples():
        g.add_edge(int(row.from_bus), int(row.to_bus))
    if hasattr(net, "trafo"):
        for row in net.trafo.loc[net.trafo.in_service].itertuples():
            g.add_edge(int(row.hv_bus), int(row.lv_bus))
    return g


def compute_positions(net=None) -> dict[int, list[float]]:
    """Deterministic layout of the intact network (Kamada-Kawai), scaled to view.
    Always computed on the healthy topology so nodes never move between scenarios."""
    return _intact_positions()


@lru_cache(maxsize=1)
def _intact_positions() -> dict[int, list[float]]:
    from backend.networks.pglib import load_network

    g = _graph(load_network())
    try:
        raw = nx.kamada_kawai_layout(g)
    except Exception:
        raw = nx.spring_layout(g, seed=42)
    if not raw:
        return {}

    xs = [p[0] for p in raw.values()]
    ys = [p[1] for p in raw.values()]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    span_x = maxx - minx or 1.0
    span_y = maxy - miny or 1.0
    scale = min((VIEW_WIDTH - 2 * MARGIN) / span_x, (VIEW_HEIGHT - 2 * MARGIN) / span_y)
    off_x = (VIEW_WIDTH - span_x * scale) / 2
    off_y = (VIEW_HEIGHT - span_y * scale) / 2

    return {
        int(node): [
            round(off_x + (p[0] - minx) * scale, 1),
            round(off_y + (p[1] - miny) * scale, 1),
        ]
        for node, p in raw.items()
    }


def status_snapshot(net) -> dict:
    """Electrical status of every element, from the last power-flow solve."""
    res_bus = net.res_bus if "res_bus" in net and len(net.res_bus) else None
    vm = res_bus.vm_pu if res_bus is not None else pd.Series(dtype=float)

    buses = []
    for b in net.bus.index:
        v = None
        if b in vm.index and pd.notna(vm.at[b]) and math.isfinite(vm.at[b]):
            v = round(float(vm.at[b]), 4)
        buses.append({"id": int(b), "name": f"B{int(b)}", "in_service": bool(net.bus.at[b, "in_service"]), "vm_pu": v})

    lines = []
    loading = net.res_line.loading_percent if "res_line" in net and len(net.res_line) else pd.Series(dtype=float)
    for row in net.line.itertuples():
        val = None
        if row.Index in loading.index and pd.notna(loading.at[row.Index]) and math.isfinite(loading.at[row.Index]):
            val = round(float(loading.at[row.Index]), 1)
        lines.append({
            "id": int(row.Index),
            "from_bus": int(row.from_bus),
            "to_bus": int(row.to_bus),
            "in_service": bool(row.in_service),
            "loading_pct": val,
        })

    trafos = []
    if hasattr(net, "trafo") and len(net.trafo):
        trafo_loading = (
            net.res_trafo.loading_percent
            if "res_trafo" in net and len(net.res_trafo)
            else pd.Series(dtype=float)
        )
        for row in net.trafo.itertuples():
            val = None
            if row.Index in trafo_loading.index and pd.notna(trafo_loading.at[row.Index]) and math.isfinite(trafo_loading.at[row.Index]):
                val = round(float(trafo_loading.at[row.Index]), 1)
            trafos.append({
                "id": int(row.Index),
                "from_bus": int(row.hv_bus),
                "to_bus": int(row.lv_bus),
                "in_service": bool(row.in_service),
                "loading_pct": val,
            })

    res_gen = net.res_gen if "res_gen" in net and len(net.res_gen) else None
    gens = [
        {"id": int(i), "name": str(r["name"]), "bus": int(r.bus), "in_service": bool(r.in_service),
         "fuel": str(r.get("fuel", "")), "black_start": bool(r.get("black_start", False)),
         "p_mw": (round(float(res_gen.at[i, "p_mw"]), 1)
                  if res_gen is not None and i in res_gen.index and pd.notna(res_gen.at[i, "p_mw"]) else None),
         "max_p_mw": round(float(r.max_p_mw), 1)}
        for i, r in net.gen.iterrows()
    ]
    loads = [
        {
            "id": int(i),
            "bus": int(r.bus),
            "in_service": bool(r.in_service),
            "p_mw": round(float(r.p_mw), 2),
            "p_nominal": round(float(r.get("p_nominal", r.p_mw)), 2),
            "served_frac": round(float(r.get("served_frac", 1.0)), 3),
            "name": str(r["name"]),
        }
        for i, r in net.load.iterrows()
    ]
    ext_grids = [
        {"id": int(i), "bus": int(r.bus), "in_service": bool(r.in_service)}
        for i, r in net.ext_grid.iterrows()
    ]

    return {
        "buses": buses,
        "lines": lines,
        "trafos": trafos,
        "gens": gens,
        "loads": loads,
        "ext_grids": ext_grids,
    }


def layout_payload(net, positions: dict | None = None) -> dict:
    """Full render payload: positions + element statuses."""
    if positions is None:
        positions = compute_positions(net)
    return {"positions": positions, **status_snapshot(net)}
