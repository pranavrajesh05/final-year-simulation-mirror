"""Architecture block 6: restoration candidate generation and constraint filters.

Switching actions (operator, SWITCHING_TIME_H each unless noted):
  close_line / restore_trafo   close a tripped or repaired branch
  sync_islands                 close a branch joining two energized islands
  reenergize_substation        re-energize a substation bus and its undamaged branches
  restart_gen                  restart a tripped/repaired unit (hot-start time, RTS-GMLC)
  reconnect_load               pick up a de-energized/shed load, in cold-load-limited steps
Crew actions:
  repair                       dispatch a crew to a damaged component (repair_h, RTS-GMLC)

Filters: topological feasibility (energized terminal / cranking path),
equipment availability (damaged items must be repaired first), black-start
capability for units in de-energized areas, radiality (config, off for
transmission).
"""

from __future__ import annotations

from backend import config
from backend.simulation.contingency import key
from backend.simulation.emergency import _set_load_frac
from backend.topology.graph import build_graph, energized_buses, component_of

OUT_STATES = {"damaged", "under_repair", "repaired", "tripped"}


def _branch_buses(net, et, eid):
    row = net[et].loc[eid]
    return (int(row.from_bus), int(row.to_bus)) if et == "line" else (int(row.hv_bus), int(row.lv_bus))


def _name(net, et, eid):
    table = net.bus if et == "bus" else net[et]
    return str(table.at[eid, "name"])


def island_headroom_mw(net, bus: int, graph=None) -> float:
    """Spare active-power capability in the island containing `bus`, minus the
    operating reserve. Online units only; a de-energized island has no headroom."""
    g = graph if graph is not None else build_graph(net)
    comp = component_of(g, bus)
    if not comp:
        return 0.0
    online = net.gen.in_service & net.gen.bus.isin(comp) & (net.gen.max_p_mw > 0)
    if not online.any():
        return 0.0
    capacity = float(net.gen.loc[online, "max_p_mw"].sum())
    output = float(net.gen.loc[online, "p_mw"].sum())
    return max(0.0, capacity - output - config.ISLAND_RESERVE_FRACTION * capacity)


def cold_factor(net, idx: int) -> float:
    """Cold-load inrush applies to a feeder that is currently de-energized.

    A feeder held at reduced demand stayed energized and keeps its diversity, so
    restoring the remainder draws only the nominal demand.
    """
    return config.COLD_LOAD_MULTIPLIER if float(net.load.at[idx, "served_frac"]) <= 1e-6 else 1.0


def pickup_fraction(net, idx: int, bus: int, graph=None) -> float:
    """Largest share of load `idx` that can be picked up now, sized so the demand
    (at cold-load inrush level for dark feeders) fits the island headroom."""
    frac = float(net.load.at[idx, "served_frac"])
    remaining = 1.0 - frac
    if remaining <= 1e-6:
        return 0.0
    nominal = float(net.load.at[idx, "p_nominal"])
    if nominal <= 1e-6:
        return remaining
    affordable = island_headroom_mw(net, bus, graph) / (cold_factor(net, idx) * nominal)
    return max(0.0, min(remaining, affordable))


def outstanding(net, book: dict) -> dict:
    out = [e for e in book.values() if e["state"] in OUT_STATES]
    shed = net.load.index[(net.load.served_frac < 1 - 1e-6)]
    return {"components": out, "shed_loads": [int(i) for i in shed]}


def fully_restored(net, book: dict) -> bool:
    o = outstanding(net, book)
    return not o["components"] and not o["shed_loads"]


def unrepairable(book: dict) -> list[dict]:
    return [e for e in book.values() if e["state"] in OUT_STATES and not e.get("repairable", True)]


def switching_candidates(net, book: dict) -> tuple[list[dict], list[dict]]:
    live = energized_buses(net)
    g = build_graph(net)
    comp_of = {}
    for i, comp in enumerate(__import__("networkx").connected_components(g)):
        for b in comp:
            comp_of[b] = i
    cands, filtered = [], []

    def add(kind, et, eid, label, duration, entry=None, extra=None):
        cands.append({
            "id": f"{kind}:{et}:{eid}", "kind": kind, "element_type": et, "element_id": int(eid),
            "key": key(et, eid), "label": label, "duration_h": float(duration), "needs_crew": False,
            "book_state": entry["state"] if entry else None, **(extra or {}),
        })

    def drop(kind, et, eid, reason):
        filtered.append({"id": f"{kind}:{et}:{eid}", "kind": kind, "key": key(et, eid),
                         "label": _name(net, et, eid), "reason": reason})

    for entry in book.values():
        if entry["state"] not in ("tripped", "repaired"):
            continue
        et, eid = entry["element_type"], entry["element_id"]
        if et in ("line", "trafo"):
            a, b = _branch_buses(net, et, eid)
            kind = "close_line" if et == "line" else "restore_trafo"
            if not (net.bus.at[a, "in_service"] and net.bus.at[b, "in_service"]):
                dead = a if not net.bus.at[a, "in_service"] else b
                drop(kind, et, eid, f"terminal substation B{dead} is out of service")
                continue
            if a not in live and b not in live:
                drop(kind, et, eid, "no energized terminal (no cranking path)")
                continue
            if config.RADIALITY_REQUIRED and a in live and b in live and comp_of.get(a) == comp_of.get(b):
                drop(kind, et, eid, "would create a loop (radiality required)")
                continue
            if a in live and b in live and comp_of.get(a) != comp_of.get(b):
                kind = "sync_islands"
            verb = {"close_line": "Close line", "restore_trafo": "Restore transformer",
                    "sync_islands": "Synchronize islands via"}[kind]
            add(kind, et, eid, f"{verb} {_name(net, et, eid)} (B{a}-B{b})", config.SWITCHING_TIME_H, entry)
        elif et == "bus":
            ok_path = False
            for bet in ("line", "trafo"):
                df = net[bet]
                cols = ("from_bus", "to_bus") if bet == "line" else ("hv_bus", "lv_bus")
                for idx in df.index[(df[cols[0]] == eid) | (df[cols[1]] == eid)]:
                    other = int(df.at[idx, cols[1]] if df.at[idx, cols[0]] == eid else df.at[idx, cols[0]])
                    st = book.get(key(bet, idx), {}).get("state")
                    if other in live and st not in ("damaged", "under_repair"):
                        ok_path = True
            if ok_path:
                add("reenergize_substation", "bus", eid, f"Re-energize substation B{eid}", config.SWITCHING_TIME_H, entry)
            else:
                drop("reenergize_substation", "bus", eid, "no undamaged branch to an energized substation")
        elif et == "gen":
            bus = int(net.gen.at[eid, "bus"])
            if not net.bus.at[bus, "in_service"]:
                drop("restart_gen", et, eid, f"substation B{bus} is out of service")
            elif bus not in live and not bool(net.gen.at[eid, "black_start"]):
                drop("restart_gen", et, eid, "not black-start capable and bus is de-energized (needs cranking power)")
            else:
                add("restart_gen", et, eid, f"Restart generator {_name(net, et, eid)} at B{bus}",
                    max(config.SWITCHING_TIME_H, float(net.gen.at[eid, "start_h"])), entry)
        elif et == "load":
            bus = int(net.load.at[eid, "bus"])
            if not net.bus.at[bus, "in_service"] or bus not in live:
                drop("reconnect_load", et, eid, f"load bus B{bus} is de-energized")
            else:
                _add_pickup(net, eid, bus, g, add, drop, entry)

    booked_loads = {e["element_id"] for e in book.values() if e["element_type"] == "load" and e["state"] in OUT_STATES}
    for idx in net.load.index:
        frac = float(net.load.served_frac[idx])
        if idx in booked_loads or frac >= 1 - 1e-6:
            continue
        bus = int(net.load.at[idx, "bus"])
        if bus not in live:
            drop("reconnect_load", "load", idx, f"load bus B{bus} is de-energized")
            continue
        _add_pickup(net, idx, bus, g, add, drop, None)
    return cands, filtered


def _add_pickup(net, idx, bus, graph, add, drop, entry) -> None:
    """One pickup action per load, sized by the cold-load headroom of its island."""
    frac = float(net.load.at[idx, "served_frac"])
    step = pickup_fraction(net, idx, bus, graph)
    nominal = float(net.load.at[idx, "p_nominal"])
    if step < min(config.MIN_PICKUP_FRACTION, 1.0 - frac) - 1e-9:
        drop("reconnect_load", "load", idx,
             f"insufficient island headroom for pickup "
             f"({island_headroom_mw(net, bus, graph):.1f} MW spare, needs "
             f"{cold_factor(net, idx) * min(1.0 - frac, config.MIN_PICKUP_FRACTION) * nominal:.1f} MW)")
        return
    target = min(1.0, frac + step)
    added = (target - frac) * nominal
    partial = "" if target >= 1 - 1e-6 else " (partial)"
    add("reconnect_load", "load", idx,
        f"Pick up load {_name(net, 'load', idx)} at B{bus} (+{added:.1f} MW){partial}",
        config.SWITCHING_TIME_H, entry, {"target_frac": target, "added_mw": round(added, 2)})


def repair_candidates(net, book: dict) -> list[dict]:
    out = []
    for entry in book.values():
        if entry["state"] != "damaged" or not entry.get("repairable", True):
            continue
        et, eid = entry["element_type"], entry["element_id"]
        out.append({
            "id": f"repair:{et}:{eid}", "kind": "repair", "element_type": et, "element_id": int(eid),
            "key": entry["key"], "label": f"Dispatch crew to repair {_name(net, et, eid)}",
            "duration_h": float(entry["repair_h"]), "needs_crew": True, "book_state": "damaged",
        })
    return out


def apply_action(net, book: dict, action: dict, cold: bool = False) -> None:
    """Apply an energizing action to the network (and, for substations, its branches).

    With cold=True a load pickup is applied at its cold-load inrush level, which
    is what the physics gate checks; the committed state uses the settled demand.
    """
    kind, et, eid = action["kind"], action["element_type"], int(action["element_id"])
    if kind in ("close_line", "restore_trafo", "sync_islands"):
        net[et].at[eid, "in_service"] = True
    elif kind == "reenergize_substation":
        net.bus.at[eid, "in_service"] = True
        for bet, cols in (("line", ("from_bus", "to_bus")), ("trafo", ("hv_bus", "lv_bus"))):
            df = net[bet]
            for idx in df.index[(df[cols[0]] == eid) | (df[cols[1]] == eid)]:
                st = book.get(key(bet, idx), {}).get("state")
                if st == "tripped" and "substation" in str(book[key(bet, idx)].get("cause", "")):
                    df.at[idx, "in_service"] = True
    elif kind == "restart_gen":
        # A unit synchronizes at the prevailing bus voltage.
        bus = int(net.gen.at[eid, "bus"])
        if "res_bus" in net and bus in net.res_bus.index and net.res_bus.vm_pu.notna().get(bus, False):
            net.gen.at[eid, "vm_pu"] = float(net.res_bus.at[bus, "vm_pu"])
        net.gen.at[eid, "in_service"] = True
    elif kind == "reconnect_load":
        target = min(1.0, float(action.get("target_frac", 1.0)))
        factor = cold_factor(net, eid) if cold else 1.0
        _set_load_frac(net, eid, target)
        if factor > 1.0:
            # Verify a dark feeder against its cold-load inrush, not the settled demand.
            net.load.at[eid, "p_mw"] *= factor
            net.load.at[eid, "q_mvar"] *= factor
    else:
        raise ValueError(f"Not an energizing action: {kind}")


def commit_book(net, book: dict, action: dict, t_h: float, step: int) -> None:
    k = action["key"]
    if k in book:
        book[k]["state"] = "restored"
        book[k]["restored_at_h"] = round(t_h, 3)
        book[k]["restored_step"] = step
    if action["kind"] == "reenergize_substation":
        eid = action["element_id"]
        for bet, cols in (("line", ("from_bus", "to_bus")), ("trafo", ("hv_bus", "lv_bus"))):
            df = net[bet]
            for idx in df.index[((df[cols[0]] == eid) | (df[cols[1]] == eid)) & df.in_service]:
                bk = key(bet, idx)
                if bk in book and book[bk]["state"] == "tripped":
                    book[bk]["state"] = "restored"
                    book[bk]["restored_at_h"] = round(t_h, 3)
                    book[bk]["restored_step"] = step
    if action["element_type"] == "load" and k in book and net.load.at[action["element_id"], "served_frac"] < 1:
        book[k]["state"] = "restored"
