"""Graph view of the network: islands, energization, hop distances."""

from __future__ import annotations

import networkx as nx


def build_graph(net) -> nx.Graph:
    g = nx.Graph()
    live_bus = net.bus.index[net.bus.in_service]
    g.add_nodes_from(int(b) for b in live_bus)
    live = set(g.nodes)
    for row in net.line.loc[net.line.in_service].itertuples():
        if row.from_bus in live and row.to_bus in live:
            g.add_edge(int(row.from_bus), int(row.to_bus))
    for row in net.trafo.loc[net.trafo.in_service].itertuples():
        if row.hv_bus in live and row.lv_bus in live:
            g.add_edge(int(row.hv_bus), int(row.lv_bus))
    return g


def islands(net) -> list[set[int]]:
    return [set(c) for c in nx.connected_components(build_graph(net))]


def full_graph(net) -> nx.Graph:
    """All buses and branches regardless of status (for structural features)."""
    g = nx.Graph()
    g.add_nodes_from(int(b) for b in net.bus.index)
    for row in net.line.itertuples():
        g.add_edge(int(row.from_bus), int(row.to_bus))
    for row in net.trafo.itertuples():
        g.add_edge(int(row.hv_bus), int(row.lv_bus))
    return g


def energized_buses(net) -> set[int]:
    if "res_bus" not in net or not len(net.res_bus):
        return set()
    vm = net.res_bus.vm_pu
    return {int(b) for b in vm.index[vm.notna()] if net.bus.at[b, "in_service"]}


def component_of(g: nx.Graph, bus: int) -> set[int]:
    return set(nx.node_connected_component(g, bus)) if bus in g else set()


def hop_distance_to_generation(net) -> dict[int, int]:
    g = build_graph(net)
    sources = [int(b) for b in net.gen.loc[net.gen.in_service & (net.gen.max_p_mw > 0), "bus"] if b in g]
    if not sources:
        return {int(b): 99 for b in net.bus.index}
    dist = nx.multi_source_dijkstra_path_length(g, sources)
    return {int(b): int(dist.get(int(b), 99)) for b in net.bus.index}
