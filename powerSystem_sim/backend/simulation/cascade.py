"""Quasi-steady-state overload cascade (protection response).

After the initial damage, the most loaded branch above CASCADE_TRIP_PCT trips,
power flow is re-solved, and the process repeats. Tripped branches are
undamaged (secondary outages, TR-135 section 2.2) and only need switching.
"""

from __future__ import annotations

from backend import config
from backend.simulation.contingency import _entry, key
from backend.simulation.powerflow import run_ac


def run_cascade(net, book: dict) -> list[dict]:
    events = []
    for round_no in range(1, config.CASCADE_MAX_ROUNDS + 1):
        if not run_ac(net):
            break
        worst = None
        for et, res in (("line", net.res_line), ("trafo", net.res_trafo)):
            loading = res.loading_percent[net[et].in_service].dropna()
            if len(loading) and loading.max() > config.CASCADE_TRIP_PCT:
                idx = int(loading.idxmax())
                if worst is None or loading.max() > worst[2]:
                    worst = (et, idx, float(loading.max()))
        if worst is None:
            break
        et, idx, val = worst
        net[et].at[idx, "in_service"] = False
        cause = f"overload protection trip at {val:.0f}% (cascade round {round_no})"
        book[key(et, idx)] = _entry(net, et, idx, "tripped", cause)
        events.append({"round": round_no, "element": key(et, idx), "loading_pct": round(val, 1)})
    return events
