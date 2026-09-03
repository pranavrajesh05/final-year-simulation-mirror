"""FastAPI application: simulation & restoration endpoints."""

from __future__ import annotations

import copy
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from backend.metrics.performance_metrics import extract_state
from backend.networks import network_loader, network_registry
from backend.reporting import restoration_report
from backend.restoration import baseline_strategies, restoration_engine
from backend.simulation import power_flow, results, simulate
from backend.simulation.contingency import apply_contingency
from backend.topology.layout import compute_positions, layout_payload, status_snapshot

app = FastAPI(title="Power-System Simulation & Restoration Platform")

SESSIONS: dict[str, dict] = {}


class Outage(BaseModel):
    element_type: str
    element_id: int


class ContingencyRequest(BaseModel):
    outages: list[Outage]
    name: str = "scenario"


class PlanRequest(BaseModel):
    outages: list[Outage] = Field(default_factory=list)
    name: str = "scenario"


class ReportRequest(BaseModel):
    plan_id: str


def _net(network_id: str):
    try:
        factory = network_registry.get_factory(network_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    net = factory()
    if not network_loader.validate_base_case(net):
        raise HTTPException(status_code=400, detail="Base case did not converge")
    return net


@app.get("/networks")
def list_networks():
    return network_registry.list_networks()


@app.post("/networks/{network_id}/load")
def load_network(network_id: str):
    net = _net(network_id)
    converged = power_flow.run_power_flow(net)
    state = results.simulation_state(net, converged)
    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {"network_id": network_id, "healthy_net": copy.deepcopy(net)}
    return {
        "session_id": session_id,
        "network_id": network_id,
        "healthy_state": state,
        "layout": layout_payload(net),
        "elements": network_loader.element_catalog(net),
    }


@app.post("/networks/{network_id}/contingency")
def apply_and_simulate(network_id: str, body: ContingencyRequest):
    net = _net(network_id)
    positions = compute_positions(net)
    healthy_converged = power_flow.run_power_flow(net)
    healthy = results.simulation_state(net, healthy_converged)

    applied = apply_contingency(net, [o.model_dump() for o in body.outages])
    state = simulate.simulate_state(net)

    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {
        "network_id": network_id,
        "contingency": applied,
        "post_net": copy.deepcopy(net),
    }
    return {
        "session_id": session_id,
        "healthy_state": healthy,
        "contingency": applied,
        "post_contingency_state": state,
        "layout": layout_payload(net, positions),
    }


@app.post("/networks/{network_id}/restoration/plan")
def generate_plan(network_id: str, body: PlanRequest):
    net = _net(network_id)
    positions = compute_positions(net)
    healthy_conv = power_flow.run_power_flow(net)
    healthy = results.simulation_state(net, healthy_conv)

    apply_contingency(net, [o.model_dump() for o in body.outages])
    post = simulate.simulate_state(net)
    post_layout = status_snapshot(net)

    plan = restoration_engine.run_restoration(net, opf_verify=True)

    comparison = {
        "proposed": _summary(plan),
        "random": _summary(baseline_strategies.run_baseline(net, "random")),
        "fixed": _summary(baseline_strategies.run_baseline(net, "fixed")),
    }

    report = restoration_report.write_report(
        network_id, body.name, [o.model_dump() for o in body.outages],
        healthy, post, plan, comparison,
    )

    return {
        "plan": plan,
        "positions": positions,
        "post_layout": post_layout,
        "comparison": comparison,
        "report": report,
    }


@app.post("/networks/{network_id}/restoration/report")
def generate_report(network_id: str, body: ReportRequest):
    net = _net(network_id)
    plan = restoration_engine.run_restoration(net, opf_verify=True)
    report = restoration_report.write_report(
        network_id, body.plan_id, [], {}, {}, plan, None
    )
    return report


def _summary(result: dict) -> dict:
    return {
        "steps": result["steps"],
        "final_state": result["final_state"],
        "n_steps": len(result["steps"]),
    }
