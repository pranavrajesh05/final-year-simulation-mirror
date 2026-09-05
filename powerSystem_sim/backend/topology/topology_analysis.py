"""Topology analysis: connected components, islands, source reachability.

Distinguishes graph connectivity (NetworkX) from electrical feasibility
(pandapower power flow).
"""

from __future__ import annotations

import networkx as nx


def _source_buses(net) -> set[int]:
    buses = set(int(b) for b in net.ext_grid.loc[net.ext_grid.in_service, "bus"])
    buses |= set(int(b) for b in net.gen.loc[net.gen.in_service, "bus"])
    return buses


def build_graph(net) -> nx.Graph:
    g = nx.Graph()
    g.add_nodes_from(int(b) for b in net.bus.index)
    for row in net.line.loc[net.line.in_service].itertuples():
        g.add_edge(int(row.from_bus), int(row.to_bus))
    if hasattr(net, "trafo"):
        for row in net.trafo.loc[net.trafo.in_service].itertuples():
            g.add_edge(int(row.hv_bus), int(row.lv_bus))
    return g


def connected_components(net) -> list[list[int]]:
    g = build_graph(net)
    return [sorted(comp) for comp in nx.connected_components(g)]


def energized_regions(net) -> list[dict]:
    """List graph components with source availability.

    'has_source' means the component contains an in-service ext_grid or gen.
    Loads inside an unsourced component cannot be served.
    """
    sources = _source_buses(net)
    regions = []
    for comp in connected_components(net):
        load_buses = set(int(b) for b in net.load.loc[net.load.in_service, "bus"])
        comp_load = [b for b in comp if b in load_buses]
        regions.append(
            {
                "buses": comp,
                "has_source": bool(set(comp) & sources),
                "n_buses": len(comp),
                "load_buses": comp_load,
                "load_mw": float(net.load.loc[net.load.bus.isin(comp_load), "p_mw"].sum()),
            }
        )
    return regions


def disconnected_loads(net) -> list[dict]:
    regions = energized_regions(net)
    out = []
    for region in regions:
        if region["has_source"]:
            continue
        out.append(
            {"buses": region["load_buses"], "load_mw": region["load_mw"]}
        )
    return out


def reachable_from_sources(net) -> set[int]:
    """Buses electrically reachable from at least one source."""
    sources = _source_buses(net)
    g = build_graph(net)
    reachable: set[int] = set()
    for src in sources:
        if src in g:
            reachable |= set(nx.node_connected_component(g, src))
    return reachable


def distance_from_sources(net) -> dict[int, int]:
    """Shortest graph-hop distance from each bus to the nearest in-service
    source. Returns {bus: distance}. Buses unreachable from any source are
    given distance 10**6.
    """
    sources = _source_buses(net)
    g = build_graph(net)
    distances: dict[int, int] = {}
    for src in sources:
        if src not in g:
            continue
        for node, dist in nx.single_source_shortest_path_length(g, src).items():
            distances[node] = min(distances.get(node, 10 ** 6), dist)
    for node in g.nodes:
        distances.setdefault(node, 10 ** 6)
    return distances
