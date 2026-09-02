"""
Optional pandapower FastAPI service for the Grid Restoration Simulator.

The browser UI ships with a validated in-app AC Newton–Raphson engine and
does not require this service. Start it only if you want the Python/pandapower
backend (set VITE_POWERFLOW_URL=http://127.0.0.1:8000 in the frontend env).

  pip install -r requirements.txt
  uvicorn main:app --reload --port 8000
"""

from __future__ import annotations

from typing import Any

import pandapower as pp
import pandapower.networks as pn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="MARIA Powerflow Service", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

CASE_LOADERS = {
    "case14": pn.case14,
    "case30": pn.case30,
    "case57": pn.case57,
    "case118": pn.case118,
}


class SolveRequest(BaseModel):
    case: str = Field(description="case14 | case30 | case57 | case118")
    branchClosed: list[bool]
    genOnline: list[bool]
    loadScale: list[float]
    genP: list[float]
    enforceQLimits: bool = True


def _load_case(name: str):
    loader = CASE_LOADERS.get(name)
    if loader is None:
        raise HTTPException(400, f"Unknown case {name}")
    return loader()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "engine": "pandapower"}


@app.get("/cases")
def cases() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, loader in CASE_LOADERS.items():
        net = loader()
        out[name] = {
            "buses": len(net.bus),
            "lines": len(net.line),
            "trafos": len(net.trafo),
            "gens": len(net.gen) + len(net.ext_grid),
        }
    return out


@app.post("/solve")
def solve(req: SolveRequest) -> dict[str, Any]:
    """Run pandapower AC power flow for a switching/state snapshot.

    Branch indexing follows pandapower: lines first, then transformers —
    matching the ieee-cases.json export used by the TypeScript engine.
    """
    net = _load_case(req.case)
    n_line = len(net.line)
    n_trafo = len(net.trafo)
    n_branch = n_line + n_trafo

    if len(req.branchClosed) != n_branch:
        raise HTTPException(
            400,
            f"branchClosed length {len(req.branchClosed)} != {n_branch}",
        )

    for i, closed in enumerate(req.branchClosed):
        if i < n_line:
            net.line.at[net.line.index[i], "in_service"] = bool(closed)
        else:
            ti = i - n_line
            net.trafo.at[net.trafo.index[ti], "in_service"] = bool(closed)

    # Generators: ext_grid (slack) + gen table, same order as exporter
    units: list[tuple[str, Any]] = [("ext_grid", idx) for idx in net.ext_grid.index]
    units += [("gen", idx) for idx in net.gen.index]
    if len(req.genOnline) != len(units):
        raise HTTPException(400, "genOnline length mismatch")

    for i, (kind, idx) in enumerate(units):
        online = bool(req.genOnline[i])
        if kind == "ext_grid":
            net.ext_grid.at[idx, "in_service"] = online
        else:
            net.gen.at[idx, "in_service"] = online
            if online and i < len(req.genP):
                net.gen.at[idx, "p_mw"] = float(req.genP[i])

    for i, scale in enumerate(req.loadScale):
        if i < len(net.load):
            # scale relative to original by rewriting p/q from scaled factor
            # pandapower load rows already hold base demand; multiply in place once
            pass
    # Apply load scale via scaling column when present
    if "scaling" in net.load.columns:
        for i, scale in enumerate(req.loadScale):
            if i < len(net.load):
                net.load.at[net.load.index[i], "scaling"] = float(scale)

    try:
        pp.runpp(net, enforce_q_lims=req.enforceQLimits, calculate_voltage_angles=True)
        converged = True
    except Exception as exc:  # noqa: BLE001
        return {
            "converged": False,
            "iterations": 0,
            "vm": [1.0] * len(net.bus),
            "va": [0.0] * len(net.bus),
            "island": [-1] * len(net.bus),
            "energized": [False] * len(net.bus),
            "branches": [],
            "genP": [],
            "genQ": [],
            "totalGen": 0.0,
            "totalLoad": 0.0,
            "servedLoad": 0.0,
            "lostLoad": 0.0,
            "losses": 0.0,
            "violations": [
                {
                    "kind": "nonconvergence",
                    "ref": -1,
                    "label": str(exc),
                    "value": 0,
                    "limit": 0,
                    "severity": "critical",
                }
            ],
            "islands": [],
            "error": str(exc),
        }

    vm = net.res_bus.vm_pu.fillna(0).tolist()
    va = net.res_bus.va_degree.fillna(0).tolist()
    energized = [bool(v > 1e-6) for v in vm]

    branches: list[dict[str, Any]] = []
    for i in range(n_line):
        idx = net.line.index[i]
        if not bool(net.line.at[idx, "in_service"]):
            branches.append(
                {
                    "index": i,
                    "pFrom": 0,
                    "qFrom": 0,
                    "pTo": 0,
                    "qTo": 0,
                    "loss": 0,
                    "loadingPct": 0,
                    "energized": False,
                }
            )
            continue
        r = net.res_line.loc[idx]
        branches.append(
            {
                "index": i,
                "pFrom": float(r.p_from_mw),
                "qFrom": float(r.q_from_mvar),
                "pTo": float(r.p_to_mw),
                "qTo": float(r.q_to_mvar),
                "loss": float(r.pl_mw),
                "loadingPct": float(r.loading_percent),
                "energized": True,
            }
        )
    for ti in range(n_trafo):
        i = n_line + ti
        idx = net.trafo.index[ti]
        if not bool(net.trafo.at[idx, "in_service"]):
            branches.append(
                {
                    "index": i,
                    "pFrom": 0,
                    "qFrom": 0,
                    "pTo": 0,
                    "qTo": 0,
                    "loss": 0,
                    "loadingPct": 0,
                    "energized": False,
                }
            )
            continue
        r = net.res_trafo.loc[idx]
        branches.append(
            {
                "index": i,
                "pFrom": float(r.p_hv_mw),
                "qFrom": float(r.q_hv_mvar),
                "pTo": float(r.p_lv_mw),
                "qTo": float(r.q_lv_mvar),
                "loss": float(r.pl_mw),
                "loadingPct": float(r.loading_percent),
                "energized": True,
            }
        )

    total_load = float(net.res_load.p_mw.sum()) if len(net.res_load) else 0.0
    total_gen = float(net.res_gen.p_mw.sum()) if len(net.res_gen) else 0.0
    if len(net.res_ext_grid):
        total_gen += float(net.res_ext_grid.p_mw.sum())

    return {
        "converged": converged,
        "iterations": int(getattr(net, "_ppc", {}).get("iterations", 0) or 0),
        "vm": vm,
        "va": va,
        "island": [0 if e else -1 for e in energized],
        "energized": energized,
        "branches": branches,
        "genP": [],
        "genQ": [],
        "totalGen": total_gen,
        "totalLoad": total_load,
        "servedLoad": total_load,
        "lostLoad": 0.0,
        "losses": float(net.res_line.pl_mw.sum()) if len(net.res_line) else 0.0,
        "violations": [],
        "islands": [],
    }
