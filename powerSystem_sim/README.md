# Electrical simulation & restoration planning (architecture blocks 5–11)

Takes a flood-damage contingency list (block 4 output), simulates the damaged
IEEE 57-bus grid, and produces a sequential restoration plan in which **every
action is verified by AC power flow**. An XGBoost surrogate ranks candidate
actions so fewer power flows are needed; physics stays the final authority.

> IEEE-57 is a standardized benchmark. The Kerala 2018 flood scenarios are an
> illustrative mapping onto it, not a model of the KSEB network.

## Data sources

| Role | Dataset |
|---|---|
| Network model | PGLib-OPF v23.07 `pglib_opf_case57_ieee` (CC-BY 4.0) |
| Validation | PYPOWER power flow; PGLib published AC-OPF objective; PFΔ (NeurIPS 2025) N-1/N-2 solutions |
| Repair / start-up times | RTS-GMLC `branch.csv`, `gen.csv` (IEEE RTS-96 based) |
| Method basis | IEEE PES TR-135 (2025) |

`data/SOURCES.json` lists URLs, licenses, checksums and every modelling
assumption. pandapower's bundled `case57` is **not** used: its conversion gives
Vmin 0.72 pu instead of the reference 0.936 pu.

## Setup and run (from the repository root)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python powerSystem_sim/scripts/fetch_data.py            # add --pfdelta for the 1.6 GB PFΔ archive
.venv/bin/python powerSystem_sim/scripts/validate_grid.py         # V1-V4 model validation
.venv/bin/python powerSystem_sim/scripts/generate_dataset.py      # ~10 min, 240 random N-k scenarios
.venv/bin/python powerSystem_sim/scripts/train_surrogate.py       # XGBoost + MLP baseline
.venv/bin/python powerSystem_sim/scripts/run_demo.py              # S1-S7, all policies -> outputs/ (+ index.html backup)
.venv/bin/python -m pytest powerSystem_sim/tests
```

API and dashboard:

```bash
.venv/bin/python -m uvicorn backend.api.routes:app --app-dir powerSystem_sim --port 8000
cd grid-restoration-ui && npm install && npm run dev               # http://localhost:5173 (proxies /api)
```

Static backup (no server needed): `powerSystem_sim/outputs/index.html`, per-scenario charts and CSVs in `outputs/<scenario>/`.

## Pipeline

| Block | What happens | Code |
|---|---|---|
| 4→5 contract | `scenarios/*.json`: `component_type`, `id`, `status` (`out`/`derated`), `derate_pct`, `repair_h`, `repairable`, `risk`, `flood_depth_m`, plus `load_priority` (3 = critical feeder, 2 = important, 1 = normal) | `simulation/contingency.py` |
| 5 Simulation | inject damage (substation outage trips connected equipment) → AC power flow with a reference per island and proportional generator response → overload protection cascade → emergency minimum load shedding + redispatch (AC-OPF at constant power factor; AC-verified fallbacks) | `simulation/` |
| 6 Candidates | close line / restore transformer / synchronize islands / re-energize substation / restart generator / pick up load; load pickups are **sized by island headroom at the cold-load inrush level**; filters: energized terminal, substation in service, black-start capability, sufficient headroom; damaged items go to repair crews (equipment marked `repairable: false` never does) | `restoration/actions.py` |
| 7 ML surrogate | 43 features (grid state, action, location, topology, flood risk) → predicted S(a), ΔMW, Vmin, max loading, feasibility | `ml/` |
| 8 Ranking | **critical feeders first** (priority tier, all policies), then S(a) = w1·L + w2·B + w3·T + w4·V − w5·O with a priority-weighted load term; hybrid ranks by ML and takes the top-K first | `restoration/verification.py`, `policies.py` |
| 9 Verification | AC power flow: PGLib voltage limits (0.94–1.06 pu), branch ratings, generator P/Q limits, no de-energization, no lost load; optional corrective OPF redispatch | `restoration/verification.py` |
| 10 Sequencing | event-driven clock: crews repair in parallel (RTS-GMLC durations) while operators switch; stops when fully restored or nothing feasible remains | `restoration/engine.py` |
| 11 Output | step rationale, KPIs (total and critical load, served at 6/24/72 h, still-unserved MW, energy not served), policy comparison, JSON/CSV/PNG/HTML | `reporting/`, `api/routes.py` |

Policies compared under the identical gate and the same critical-first rule:
`hybrid_ml`, `ac_only` (every candidate simulated), `priority_pjm` (industry rule order).

A plan does **not** always end at 100%: equipment marked `repairable: false`, or
load that cannot be picked up within voltage/thermal/generation limits, stays
unserved and is reported with the reason.

## Limitations (reported, not hidden)

- Quasi-steady-state only: no transient or frequency dynamics during switching.
- Cold-load pickup is a single documented multiplier, not a decaying time profile.
- Load priority classes are illustrative; a real deployment takes them from the utility's customer database.
- Cascade trip threshold, crews, switching time, substation dewatering time and
  score weights are documented assumptions (see `config.py`, `SOURCES.json`).
- Repair durations are RTS-GMLC class medians, not component-specific data.
- Greedy sequencing is a baseline; no optimality claim is made.
