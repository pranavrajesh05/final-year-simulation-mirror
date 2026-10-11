"""Scenario contract (architecture block 4 -> 5) and contingency injection.

Scenario JSON:
{
  "id": "S1", "name": "...", "description": "...",
  "source": "manual" | "flood_pipeline" | "random_ensemble",
  "contingencies": [
    {"component_type": "line|trafo|gen|load|bus", "id": 12,
     "status": "out" | "derated", "derate_pct": 40,
     "repair_h": 11, "repairable": true,
     "risk": "high|medium|low", "flood_depth_m": 1.2, "note": "..."}
  ],
  "load_priority": {"12": 3, "9": 2}      # optional: 3 = critical, 2 = important, 1 = normal
}

"repairable": false marks equipment that cannot be repaired within the planning
horizon (destroyed transformer, unit awaiting replacement); it never becomes a
restoration candidate and the plan reports the load that stays unserved.

Component status book (one entry per affected element):
  damaged  - physically damaged, needs a crew for repair_h before energizing
  tripped  - undamaged but switched out (protection / substation outage)
  derated  - in service with reduced capability
"""

from __future__ import annotations

import json

from backend import config

ELEMENT_TYPES = ("line", "trafo", "gen", "load", "bus")
RISK_LEVELS = {"low": 1, "medium": 2, "high": 3}


def key(etype: str, eid: int) -> str:
    return f"{etype}:{int(eid)}"


def load_scenario(scenario_id: str) -> dict:
    path = config.SCENARIO_DIR / f"{scenario_id}.json"
    if not path.exists():
        raise KeyError(f"Unknown scenario '{scenario_id}'")
    return json.loads(path.read_text())


def list_scenarios() -> list[dict]:
    out = []
    for path in sorted(config.SCENARIO_DIR.glob("*.json")):
        s = json.loads(path.read_text())
        out.append({k: s.get(k) for k in ("id", "name", "description", "source")} | {
            "n_contingencies": len(s.get("contingencies", []))})
    return out


def validate_scenario(net, scenario: dict) -> list[str]:
    errors = []
    for i, c in enumerate(scenario.get("contingencies", [])):
        et = c.get("component_type")
        if et not in ELEMENT_TYPES:
            errors.append(f"contingency {i}: unknown component_type '{et}'")
            continue
        table = net.bus if et == "bus" else net[et]
        if int(c.get("id", -1)) not in table.index:
            errors.append(f"contingency {i}: {et} id {c.get('id')} does not exist")
        if not isinstance(c.get("repairable", True), bool):
            errors.append(f"contingency {i}: repairable must be true or false")
        if c.get("status", "out") not in ("out", "derated"):
            errors.append(f"contingency {i}: status must be 'out' or 'derated'")
        if c.get("status") == "derated" and not (0 < float(c.get("derate_pct", 0)) < 100):
            errors.append(f"contingency {i}: derate_pct must be in (0, 100)")
    return errors


def apply_load_priorities(net, scenario: dict) -> None:
    """Priority classes from the damage assessment (3 = critical, 2 = important, 1 = normal)."""
    for load_id, level in (scenario.get("load_priority") or {}).items():
        idx = int(load_id)
        if idx in net.load.index:
            net.load.at[idx, "priority"] = float(level)


def _entry(net, etype, eid, state, cause, c=None):
    c = c or {}
    table = net.bus if etype == "bus" else net[etype]
    default_repair = float(table.at[eid, "repair_h"]) if "repair_h" in table else 0.0
    return {
        "key": key(etype, eid), "element_type": etype, "element_id": int(eid),
        "name": str(table.at[eid, "name"]), "state": state, "cause": cause,
        "repair_h": float(c.get("repair_h", default_repair)) if state == "damaged" else 0.0,
        "repairable": bool(c.get("repairable", True)) if state == "damaged" else True,
        "risk": c.get("risk"), "flood_depth_m": c.get("flood_depth_m"),
        "derate_pct": c.get("derate_pct"), "note": c.get("note"),
        "source_event_id": c.get("source_event_id"),
        "source_asset_ids": c.get("source_asset_ids") or [],
        "exposure_evidence": c.get("exposure_evidence"),
        "damage_rule_id": c.get("damage_rule_id"),
        "mapping_batch_id": c.get("mapping_batch_id"),
        "mapping_method": c.get("mapping_method"),
        "mapping_seed": c.get("mapping_seed"),
        "proxy_criticality_stratum": c.get("proxy_criticality_stratum"),
        "assumption_ids": c.get("assumption_ids") or [],
    }


def apply_contingencies(net, scenario: dict) -> dict:
    """Mutate net; return the status book {key: entry}."""
    errors = validate_scenario(net, scenario)
    if errors:
        raise ValueError("; ".join(errors))
    book: dict[str, dict] = {}
    apply_load_priorities(net, scenario)

    for c in scenario.get("contingencies", []):
        et, eid = c["component_type"], int(c["id"])
        if c.get("status", "out") == "derated":
            _derate(net, et, eid, float(c["derate_pct"]) / 100.0)
            book[key(et, eid)] = _entry(net, et, eid, "derated", "flood derating", c)
            continue
        book[key(et, eid)] = _entry(net, et, eid, "damaged", c.get("note") or "flood damage", c)
        if et == "bus":
            _outage_bus(net, eid, book)
        elif et == "load":
            net.load.at[eid, "in_service"] = False
            net.load.at[eid, "served_frac"] = 0.0
        else:
            net[et].at[eid, "in_service"] = False
    return book


def _derate(net, et, eid, frac):
    if et == "line":
        net.line.at[eid, "max_i_ka"] *= (1 - frac)
    elif et == "trafo":
        net.trafo.at[eid, "sn_mva"] *= (1 - frac)
    elif et == "gen":
        net.gen.at[eid, "max_p_mw"] *= (1 - frac)
        net.gen.at[eid, "p_setpoint"] = min(net.gen.at[eid, "p_setpoint"], net.gen.at[eid, "max_p_mw"])
    elif et == "load":
        net.load.at[eid, "p_mw"] *= (1 - frac)
        net.load.at[eid, "q_mvar"] *= (1 - frac)
        net.load.at[eid, "served_frac"] = 1 - frac


def _outage_bus(net, bus: int, book: dict) -> None:
    """Substation outage: the bus and everything connected to it goes out.
    Connected equipment that is not itself damaged is recorded as tripped."""
    net.bus.at[bus, "in_service"] = False
    cause = f"substation B{bus} outage"
    incident = [
        ("line", net.line.index[(net.line.from_bus == bus) | (net.line.to_bus == bus)]),
        ("trafo", net.trafo.index[(net.trafo.hv_bus == bus) | (net.trafo.lv_bus == bus)]),
        ("gen", net.gen.index[net.gen.bus == bus]),
        ("load", net.load.index[net.load.bus == bus]),
    ]
    for et, idxs in incident:
        for i in idxs:
            if net[et].at[i, "in_service"]:
                net[et].at[i, "in_service"] = False
                if et == "load":
                    net.load.at[i, "served_frac"] = 0.0
                book.setdefault(key(et, i), _entry(net, et, i, "tripped", cause))
