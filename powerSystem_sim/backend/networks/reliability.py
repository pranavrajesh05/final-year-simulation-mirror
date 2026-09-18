"""Repair and start-up durations from RTS-GMLC (IEEE RTS-96 based).

Used values (component class medians):
  line repair      = median(branch.Duration | Tr Ratio == 0)
  transformer      = median(branch.Duration | Tr Ratio > 0)
  generator MTTR   = median(gen."MTTR Hr" | Unit Type)
  generator start  = median(gen."Start Time Hot Hr" | Unit Type)
The RTS-GMLC values are assigned to IEEE-57 components by class; they are not
component-specific measurements for this benchmark.
"""

from __future__ import annotations

from functools import lru_cache

import pandas as pd

from backend import config


@lru_cache(maxsize=1)
def tables() -> dict:
    branch = pd.read_csv(config.RTS_BRANCH_CSV)
    gen = pd.read_csv(config.RTS_GEN_CSV)
    is_trafo = branch["Tr Ratio"] > 0
    by_unit = gen.groupby("Unit Type")
    return {
        "line_repair_h": float(branch.loc[~is_trafo, "Duration"].median()),
        "trafo_repair_h": float(branch.loc[is_trafo, "Duration"].median()),
        "line_durations": branch.loc[~is_trafo, "Duration"].astype(float).tolist(),
        "trafo_durations": branch.loc[is_trafo, "Duration"].astype(float).tolist(),
        "gen_mttr_h": by_unit["MTTR Hr"].median().astype(float).to_dict(),
        "gen_start_h": by_unit["Start Time Hot Hr"].median().astype(float).to_dict(),
    }


def gen_times(fuel: str) -> tuple[float, float]:
    t = tables()
    unit = config.FUEL_TO_RTS_UNIT.get(fuel, "STEAM")
    return t["gen_mttr_h"].get(unit, 40.0), min(t["gen_start_h"].get(unit, 3.0), 24.0)


def annotate_network(net) -> None:
    t = tables()
    net.line["repair_h"] = t["line_repair_h"]
    net.trafo["repair_h"] = t["trafo_repair_h"]
    times = [gen_times(f) for f in net.gen["fuel"]]
    net.gen["repair_h"] = [m for m, _ in times]
    net.gen["start_h"] = [s for _, s in times]
    net.bus["repair_h"] = config.SUBSTATION_RESTORE_H


def summary() -> dict:
    t = tables()
    return {
        "line_repair_h_median": t["line_repair_h"],
        "trafo_repair_h_median": t["trafo_repair_h"],
        "gen_mttr_h_by_rts_unit": t["gen_mttr_h"],
        "gen_hot_start_h_by_rts_unit": t["gen_start_h"],
        "fuel_to_rts_unit": config.FUEL_TO_RTS_UNIT,
    }
