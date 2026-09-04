# Power-System Simulation & Restoration Platform

Standalone module implementing the complete simulation workflow from
`simulation_plan.md`: load a benchmark network → inject electrical
contingencies → simulate the actual post-contingency state → assess impact →
generate and evaluate a data-driven restoration plan.

Every electrical value shown is produced by a real **pandapower** AC power-flow
(or OPF) solve. No fabricated numbers.

## Layout

```
powerSystem_sim/
  backend/
    config.py                    # thresholds, scoring weights, normalization (documented)
    networks/                    # registry + loader (IEEE 57 primary; 14/30/118 available)
    simulation/                  # power flow, contingency (line/trafo/gen/bus/multi),
                                 #   load shedding, base case, results
    topology/                    # islands, components, source reachability (networkx)
    metrics/                     # metric extraction + NORMAL/DEGRADED/PARTIAL/BLACKOUT
    restoration/                 # candidate gen/eval, scoring, OPF verifier, engine,
                                 #   baseline strategies (random / fixed)
    reporting/                   # Markdown restoration report writer
    api/routes.py                # FastAPI app + endpoints
    reports/                     # generated .md reports + .png recovery traces
  run_experiment.py              # scenarios A-F + strategy comparison
```

## Setup

```bash
# from the repo root
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Run the offline experiment (recommended first check)

```bash
.venv/bin/python powerSystem_sim/run_experiment.py
```

Runs scenarios A–F on IEEE-57, prints a comparison of the proposed strategy vs
random / fixed-sequential baselines, and writes a Markdown report per scenario
to `powerSystem_sim/backend/reports/`.

## Run the API

```bash
.venv/bin/python -m uvicorn backend.api.routes:app --reload --host 0.0.0.0 --port 8000 --app-dir powerSystem_sim
```

Endpoints (all values from real power-flow/OPF solves):

| Method | Path | Purpose |
|---|---|---|
| GET | `/networks` | list available models |
| POST | `/networks/{id}/load` | healthy base case + element catalogs + **network layout** |
| POST | `/networks/{id}/contingency` | apply outages, simulate impact + degraded-state layout |
| POST | `/networks/{id}/restoration/plan` | staged plan (each step carries its own status layout) + strategy comparison + report |
| POST | `/networks/{id}/restoration/report` | (re)generate the Markdown report |

Layout payloads (`backend/topology/layout.py`) contain deterministic node
positions (computed once on the intact network) plus the electrical status of
every bus/line/trafo/gen/load per state, so the dashboard can render the
degradation frame-by-frame without doing any math itself.

## Dashboard (React/Vite)

```bash
cd maria-simulation-ui
npm install
npm run dev      # proxies /api -> http://localhost:8000
```

## Key modeling decisions (also documented in code)

- **Thermal-rating normalization**: the shipped IEEE-57 branch kA ratings are
  unrealistically high (`loading_percent ~1%`). `NORMALIZE_THERMAL_RATINGS`
  rescales ratings so the base-case peak loading is 80%, preserving the real
  relative flow distribution (`backend/config.py`).
- **Voltage is a soft metric, thermal is a hard gate**: IEEE-57 has a natively
  low-voltage zone (~0.72 p.u. at buses 30–35). Voltage violations are reported
  and used as a scoring relief/penalty, but only thermal overloads and
  non-convergence hard-reject a candidate.
- **Load shedding**: if a severe contingency makes AC power flow diverge (e.g.
  generation deficiency), load is shed in a documented order
  (far-from-source first, then largest) until a feasible operating point is
  found — the reported "load served" is a real result of that loop.
- **Restoration is sequential, not transient**: each step restores one
  component and re-runs AC power flow; scores rank candidates by electrical
  impact; committed steps are OPF-verified (AC-OPF with DC-OPF fallback,
  fail-open).
