"""Candidate restoration action generation.

For the first version, one component is restored per step.
A failed (out-of-service) component is assumed restorable unless it is a bus
or external grid (handled separately via black-start assumption).
"""

from __future__ import annotations

import pandapower as pp


def failed_components(net: pp.pandapowerNet) -> dict:
    """Collect failed (out-of-service, restorable) components by type."""
    failed = {
        "line": [int(i) for i in net.line.index[~net.line.in_service]],
        "trafo": [int(i) for i in net.trafo.index[~net.trafo.in_service]]
        if hasattr(net, "trafo")
        else [],
        "gen": [int(i) for i in net.gen.index[~net.gen.in_service]],
        "load": [int(i) for i in net.load.index[~net.load.in_service]],
    }
    return failed


def generate_candidates(net: pp.pandapowerNet) -> list[dict]:
    """Generate one candidate action per failed restorable component.

    Black-start assumption (documented): generators are restored first when
    present, since re-energizing without a source is impossible.
    """
    failed = failed_components(net)
    candidates = []
    for gen_id in failed["gen"]:
        candidates.append({"element_type": "gen", "element_id": gen_id})
    for line_id in failed["line"]:
        candidates.append({"element_type": "line", "element_id": line_id})
    for trafo_id in failed["trafo"]:
        candidates.append({"element_type": "trafo", "element_id": trafo_id})
    for load_id in failed["load"]:
        candidates.append({"element_type": "load", "element_id": load_id})
    return candidates


def restore_element(net: pp.pandapowerNet, action: dict) -> None:
    etype = action["element_type"]
    eid = int(action["element_id"])
    if etype == "line":
        net.line.at[eid, "in_service"] = True
    elif etype == "trafo":
        net.trafo.at[eid, "in_service"] = True
    elif etype == "gen":
        net.gen.at[eid, "in_service"] = True
    elif etype == "load":
        net.load.at[eid, "in_service"] = True
    else:
        raise ValueError(f"Unsupported element type: {etype}")
