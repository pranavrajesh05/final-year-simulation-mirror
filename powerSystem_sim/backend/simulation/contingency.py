"""Contingency application: turn components out of service."""

from __future__ import annotations

import pandapower as pp


def apply_outage(net: pp.pandapowerNet, element_type: str, element_id: int) -> None:
    """Take a single component out of service.

    Bus outages cascade: all incident lines/trafos and connected gens/loads
    are de-energized (documented in simulation_plan.md section 10).
    """
    element_type = element_type.lower()
    if element_type == "line":
        net.line.at[int(element_id), "in_service"] = False
    elif element_type in ("trafo", "transformer"):
        net.trafo.at[int(element_id), "in_service"] = False
    elif element_type in ("gen", "generator"):
        net.gen.at[int(element_id), "in_service"] = False
    elif element_type == "load":
        net.load.at[int(element_id), "in_service"] = False
    elif element_type == "bus":
        _outage_bus(net, int(element_id))
    elif element_type == "ext_grid":
        net.ext_grid.at[int(element_id), "in_service"] = False
    else:
        raise ValueError(f"Unsupported element type: {element_type}")


def _outage_bus(net: pp.pandapowerNet, bus_id: int) -> None:
    net.bus.at[bus_id, "in_service"] = False
    net.line.loc[net.line.from_bus == bus_id, "in_service"] = False
    net.line.loc[net.line.to_bus == bus_id, "in_service"] = False
    if hasattr(net, "trafo"):
        net.trafo.loc[net.trafo.hv_bus == bus_id, "in_service"] = False
        net.trafo.loc[net.trafo.lv_bus == bus_id, "in_service"] = False
    net.gen.loc[net.gen.bus == bus_id, "in_service"] = False
    net.load.loc[net.load.bus == bus_id, "in_service"] = False
    net.ext_grid.loc[net.ext_grid.bus == bus_id, "in_service"] = False


def apply_contingency(net: pp.pandapowerNet, outages: list[dict]) -> list[dict]:
    """Apply a list of {element_type, element_id} outages. Returns applied log."""
    applied = []
    for item in outages:
        apply_outage(net, item["element_type"], int(item["element_id"]))
        applied.append(
            {"element_type": item["element_type"], "element_id": int(item["element_id"])}
        )
    return applied
