# Electrical Simulation & Restoration Planning
## System Design and Implementation Plan (Phase 2, updated 18 Sep 2026)

This document describes the electrical side of the project (architecture blocks
5–11 in `Phase2/archi.jpeg`) **as implemented** in `powerSystem_sim/` and
`grid-restoration-ui/`. Sections marked *Future* are not yet built.

Scope was deliberately narrowed (three ranking policies, no PDF export, four
dashboard tabs) and the restoration model deepened where it affects real
decisions: load priority, cold-load pickup and equipment that cannot be repaired.

---

# 1. Scope

The module takes a flood-damage **contingency list** (output of the asset impact
assessment, block 4), simulates the damaged power system, and produces a
**sequential, physics-verified restoration plan** with an explanation for every step.

```text
Contingency list (block 4)
        ↓
Damaged grid simulation (block 5)
        ↓
Candidate restoration actions (block 6)
        ↓
ML surrogate prediction (block 7)
        ↓
Ranking by S(a) + Top-K (block 8)
        ↓
AC power-flow verification gate (block 9)
        ↓
Sequential restoration with repair crews (block 10)
        ↓
Explainable plan, KPIs, reports, dashboard (block 11)
```

Core principle: **AI proposes or accelerates; AC power flow verifies.** Every
electrical value shown comes from a pandapower solve; nothing is animated or
predefined.

Out of scope here: flood segmentation, H3 mapping and GIS overlay (done by the
team's computer-vision pipeline), transient/frequency dynamics.

---

# 2. What changed from the earlier plan

| Earlier plan / prototype | Now | Why |
|---|---|---|
| `pandapower.networks.case57()` | IEEE-57 built from **PGLib-OPF v23.07** | bundled case is mis-converted (invented kV levels, taps on wrong side): Vmin 0.72 pu vs reference 0.936 pu |
| Thermal ratings rescaled to 80% peak | Real `rate_a` from PGLib | no ad-hoc normalization needed |
| Voltage as a soft penalty | Voltage is a **hard gate** (PGLib limits 0.94–1.06 pu) | healthy OPF operating point is violation-free |
| Single ext_grid slack absorbs everything | One reference per island + proportional generator response | generator loss and islanding become physically meaningful |
| Distance-based load shedding | **Minimum load-shedding AC-OPF** at constant power factor | defensible emergency control |
| One element flipped per step, no time | **Event-driven clock**: crews repair in parallel (RTS-GMLC durations) while operators switch | enables energy-not-served (ENS) and time-to-restore metrics |
| Damaged = restorable | Distinguishes **damaged** (needs repair) vs **tripped** (switchable) vs **derated** | TR-135 §2.2 primary vs secondary outages |
| Random / fixed baselines with different feasibility rules | 3 policies under **the same gate** and the same critical-first rule | fair comparison, smaller surface |
| No ML | XGBoost surrogate + MLP baseline, Top-K verification | Phase 2 computational contribution |
| No validation | V1–V4 validation against PYPOWER, PGLib baseline, PFΔ | credibility |
| Every load equal; full-block pickup; always 100% restored | **Priority feeders first**, **cold-load-limited pickup**, **unrepairable equipment**, load served at 6/24/72 h | a restoration plan has to say *what comes back, for whom, and by when* |

---

# 3. Data sources

| Role | Dataset | Use |
|---|---|---|
| Network model | PGLib-OPF v23.07 `pglib_opf_case57_ieee` (CC-BY 4.0) | buses, branches, taps, shunts, `rate_a`, generator P/Q limits, costs |
| OPF reference | PGLib `BASELINE.md` (PowerModels.jl) | published AC-OPF objective 37,589 $/h |
| Power-flow reference | PFΔ benchmark, case57 N-1/N-2 (NeurIPS 2025, CC-BY 4.0) | re-solve published instances |
| Independent solver | PYPOWER 5.1 | cross-check pandapower |
| Repair / start times | RTS-GMLC `branch.csv`, `gen.csv` (IEEE RTS-96 based) | line 11 h, transformer 768 h, unit MTTR and hot-start by type |
| Method basis | IEEE PES TR-135 (2025) | design principles (§14) |

Provenance (URLs, licenses, SHA-256, assumptions): `powerSystem_sim/data/SOURCES.json`.

> IEEE-57 is a standardized benchmark. The Kerala 2018 flood scenarios are an
> illustrative mapping onto it, **not** a model of the KSEB network.

---

# 4. Network model (`backend/networks/`)

1. Parse `pglib_opf_case57_ieee.m` (57 buses, 80 branches, 7 units incl. 3 synchronous condensers, 42 loads).
2. Solve AC-OPF with PYPOWER; objective matches the PGLib baseline.
3. Build the pandapower network from the OPF-dispatched case.
4. Model the bus-1 slack unit as a generator (not an ext_grid) so distributed response uses real setpoints.
5. Annotate: fuel (COW / NG / SYNC), black-start capability (NG units, assumption), repair and start times (RTS-GMLC), nominal loads, healthy branch flows.

Healthy state: 1,250.8 MW served, V 0.950–1.060 pu, max line loading 74.6%, no violations.

---

# 5. Validation (`backend/validation/crosscheck.py`, `scripts/validate_grid.py`)

| Check | Method | Result |
|---|---|---|
| V1 base case | pandapower vs PYPOWER on PGLib case | max \|ΔVm\| 2.5e-12 pu |
| V2 OPF objective | computed vs published PGLib baseline | 37,589.34 vs 37,589 $/h (9e-6) |
| V3 N-1 sweep | all 80 branch outages, pandapower vs PYPOWER | 78 both converged, max \|ΔVm\| 8e-8 pu; 1 case PYPOWER diverges, pandapower converges |
| V4 PFΔ | 300 N-1 + 300 N-2 instances (branch and generator outages) re-solved vs published solution | 299/300 each converge, max \|ΔVm\| 7.5e-6 pu; the 2 non-converged are near-collapse cases (Vmin ≈ 0.6 pu) where PYPOWER also diverges |

PFΔ comparison uses the published PV setpoints (solution Vm, Pg) because PFΔ
instances are solved from generated operating points.

---

# 6. Contingency contract (block 4 → 5)

`powerSystem_sim/scenarios/*.json` (also accepted by `POST /scenarios/custom`):

```json
{
  "id": "S6", "name": "Severe mixed flood damage", "source": "flood_pipeline",
  "contingencies": [
    {"component_type": "bus",  "id": 8,  "status": "out", "repair_h": 72, "risk": "high", "flood_depth_m": 1.5},
    {"component_type": "line", "id": 10, "status": "out", "risk": "high", "flood_depth_m": 1.6},
    {"component_type": "gen",  "id": 6,  "status": "derated", "derate_pct": 50, "risk": "medium"}
  ]
}
```

- `component_type`: `line | trafo | gen | load | bus` (bus = substation)
- `repairable: false`: destroyed equipment that cannot be fixed inside the horizon; never becomes a candidate and its load is reported as permanently unserved
- `load_priority`: `{load_id: 3|2|1}` — 3 = critical feeder (hospital, water, telecom), 2 = important, 1 = normal
- `status`: `out` (damaged, needs repair) or `derated` (reduced rating / Pmax / demand)
- `repair_h`: optional; defaults to RTS-GMLC class median
- `risk`, `flood_depth_m`: carried into ML features and reports

Component states in the status book:

```text
damaged      → needs a crew for repair_h, then becomes "repaired" (switchable)
tripped      → undamaged, switched out (substation outage, protection); switchable now
derated      → in service with reduced capability
under_repair → crew assigned
restored     → back in service
```

A substation (bus) outage takes out every connected line, transformer, unit and
load; connected equipment that is not itself damaged is recorded as **tripped**.

---

# 7. Damaged-state simulation (block 5, `backend/simulation/`)

```text
Healthy OPF operating point
        ↓
Inject contingencies (out / derated / substation cascade)
        ↓
AC power flow  (immediate state)
        ↓
Protection cascade: trip most-loaded branch > 120 %, re-solve, repeat
        ↓
Emergency control:
   1. AC-OPF minimum load shedding + redispatch
      (VOLL-weighted, constant power factor via damped fixed-point on Q)
   2. DC-OPF shedding, AC re-verified
   3. sensitivity-guided shedding near violations, AC-verified each round
        ↓
AC power flow  (damaged state, violation-free unless reported)
```

**Power flow** (`powerflow.py`): each energized island gets its own reference
(original slack if present, else largest unit); island imbalance is shared by
online units ∝ Pmax within limits; islands without a unit with active-power
capability are de-energized. Newton-Raphson with reactive limits enforced.

**Metrics** (`metrics/state.py`): served / unsupplied MW, load served %,
energized buses, islands, Vmin/Vmax, voltage violations (0.95–1.05 pu report
band), gate violations (PGLib limits), max line/transformer loading, overloaded
branches, generator P/Q limit violations, losses, state class
(NORMAL / DEGRADED / PARTIAL BLACKOUT / SEVERE BLACKOUT).

---

# 8. Candidate generation (block 6, `restoration/actions.py`)

Switching actions (operator; 0.25 h each unless noted):

| Kind | Meaning |
|---|---|
| `close_line` / `restore_trafo` | close a tripped or repaired branch |
| `sync_islands` | close a branch joining two energized islands |
| `reenergize_substation` | re-energize a bus and its undamaged tripped branches |
| `restart_gen` | restart a unit (RTS-GMLC hot-start time); synchronizes at the prevailing bus voltage |
| `reconnect_load` | pick up a load; the step is **sized by island headroom at the cold-load inrush level** |

Crew action: `repair` (damaged component, RTS-GMLC duration, one crew).

Constraint filters (reason recorded for the dashboard):
- topological feasibility: at least one terminal energized (cranking path)
- terminal substation must be in service
- equipment availability: damaged items must be repaired first
- black-start: a non-black-start unit on a de-energized bus is filtered
- headroom: a pickup whose (cold) demand exceeds the island's spare capacity minus reserve is filtered
- radiality: configurable, off for meshed transmission

---

# 9. ML surrogate (block 7, `backend/ml/`)

**Data** (TR-135: data scarcity -> simulation): 240 seeded random flood-like N-k
scenarios (lines, transformers, units, substations, deratings, some marked
unrepairable; repair times sampled from RTS-GMLC; random priority feeders). The
AC-only policy evaluates every candidate at every decision with a full AC power
flow; each evaluation is one labelled sample. Result: **26,203 samples from
233 scenarios** (64 % of candidates pass the gate). Demo scenarios S1-S7 are never used.

**Features (47)**: grid state (served %, energized %, Vmin/Vmax, max loading,
islands, violations, online capacity, headroom, outstanding components, shed MW),
action kind and element type (one-hot), location (terminal energization and
voltage, hop distance to generation, degree), rating, healthy flow, added load,
dark load behind a branch, island-sync flag, local loading, unit Pmax,
black-start flag, duration, flood risk, flood depth, load priority, critical
flag, island headroom, cold-load demand of the step, headroom margin.

**Targets**: S(a), ΔMW served, post-action Vmin, post-action max loading, gate feasibility.

**Models**: XGBoost (primary), MLP (baseline); GNN deferred to Phase 3.
Split: GroupShuffleSplit **by scenario**, 80/20 (47 unseen test scenarios).

| Metric (unseen scenarios) | XGBoost | MLP |
|---|---|---|
| Feasibility accuracy / ROC AUC | 0.869 / 0.913 | 0.834 / 0.869 |
| AC-best action = ML top-1 | 63.0 % | 38.1 % |
| AC-best action within ML top-5 | 89.3 % | 77.5 % |
| R² S(a) / ΔMW / Vmin / max loading | 0.21 / 0.78 / 0.91 / 0.98 | 0.18 / 0.72 / 0.77 / 0.97 |
| Inference per candidate | 0.009 ms | — |
| AC evaluation per candidate (reference) | 18.0 ms | |

The low R² on S(a) is acceptable because predictions are only used to *order*
candidates and the Top-K are always AC-verified; what matters is that the
AC-best action lands in the ML top-5 in 89 % of decisions.

---

# 10. Ranking and verification (blocks 8–9, `restoration/verification.py`)

**Score**

Critical feeders are restored first: every policy orders candidates by a
priority tier (0 = picks up a critical feeder, 1 = everything else) before the
score, mirroring utility practice. Within a tier:

```text
S(a) = w1·L + w2·B + w3·T + w4·V − w5·O

L  priority-weighted served-load recovery / total priority-weighted load
B  newly energized buses / total buses
T  overloaded branches relieved / max(1, overloaded before)
V  voltage-band violations removed / total buses
O  new overloaded branches
weights: w1 = 1.0, w2 = 0.3, w3 = 0.2, w4 = 0.1, w5 = 0.5  (hand-set baseline)
```

Sensitivity (measured before the priority and cold-load changes): halving or doubling any
weight changed ENS by < 0.1 % on S3 and S5. To be re-run on the current model.

**Physics gate** (every committed action):

```text
Apply action to a network copy
        ↓
AC power flow converges?                          no → reject
        ↓
Voltage within PGLib bus limits (0.94–1.06 pu)?   no → reject*
Branch loading ≤ 100 % rate_a?                    no → reject*
Generator P/Q within limits?                      no → reject*
No previously energized bus lost?                 no → reject
No served load lost?                              no → reject
        ↓
accept
* unless the same element already violated before and the action does not worsen it
```

Corrective options before final rejection:
1. **OPF redispatch** (loads fixed): up to 2 attempts per decision in rank order, plus up to 6 more before the clock waits for repairs.
2. **Cranking-path curtailment**: for substation, unit or branch energization when all units are at limits, an AC-verified temporary curtailment of at most **20 MW** (assumption); reported in the step rationale.

---

# 11. Sequential restoration engine (block 10, `restoration/engine.py`)

```text
t = 0 (damaged state), 3 crews
loop:
  1. repairs finished by t → component "repaired"
  2. free crews dispatched to damaged components in policy order
  3. switching candidates generated → ranked by policy → verified in rank order
     first accepted action is committed; t += action duration
  4. if nothing can be switched: t jumps to next repair completion
stop: fully restored, or no feasible action and no pending repair
```

Load pickups are sized so the demand (1.5x cold-load inrush for a de-energized
feeder) fits the island's spare capacity minus a 5 % reserve; the gate checks the
inrush level, then the committed state settles to nominal demand.

Recorded per step: time, action, rank / candidates, rejected candidates with
reasons, filtered actions, score breakdown, ML prediction vs AC result,
redispatch or curtailment, full state, network snapshot, and a text rationale:

> Re-energize substation B8: +1 buses energized, improves voltage profile. Why:
> ranked #8 of 60 candidates by hybrid_ml; 7 higher-ranked candidate(s) rejected
> by the physics gate. Verified: AC power flow converged; Vmin 0.943 pu, max
> loading 27.5 %; all voltage, thermal and generator limits satisfied.

**Policies** (identical candidates, critical-first tier and gate; only the ordering of the rest differs):

| Policy | Ordering |
|---|---|
| `hybrid_ml` | ML-predicted S(a), infeasible-predicted demoted; AC verifies Top-K first |
| `ac_only` | every candidate simulated with AC; rank by actual S(a) |
| `priority_pjm` | black-start units → units by size → substations → branches by rating → loads by priority/size (TR-135 §3.4) |

A plan stops when everything is restored, when the only remaining equipment is
unrepairable, or when no candidate passes the gate — in the last case the stop
reason names what limits it (voltage, thermal or generation).

Crew dispatch order: AC- or ML-estimated value (`ac_only`, `hybrid_ml`), or type
priority with black-start units first (`priority_pjm`).

---

# 12. Metrics and outputs (block 11)

- load served (MW, %), **critical load served (%)**, unsupplied load at the end, buses energized, islands
- **load served at 6 h / 24 h / 72 h**
- losses, Vmin/Vmax, voltage violations (0.95–1.05 pu), max loading, overloads
- restoration steps, crew dispatches, duration
- **energy not served** ENS = ∫ (total load − served load) dt, over a common horizon when comparing policies
- time to 90 / 95 / 99 % load
- computation: AC solves, OPF solves, wall time, ML time, accepted within Top-K
- comparison vs `ac_only`: ENS difference, AC-solve reduction, speedup, identical actions

Outputs: JSON (dashboard), CSV (plans, crews, comparison), PNG charts,
self-contained `outputs/index.html` backup.

---

# 13. Demo scenarios and results

| ID | Scenario | Damaged state |
|---|---|---|
| S1 | River-crossing line washout (L7) | 99.97 % served |
| S2 | Flooded transformer T10 + derated L10 | 94.9 % |
| S3 | 1159 MW coal unit G8 flooded (capacity shortfall) | 64.9 % |
| S4 | River corridor N-3 (L6, L7, L10) | 98.2 % |
| S5 | Generating substation islanded (L6, L7, L19) | 76.9 %, 2 islands |
| S6 | Substation B8 + L10 + T0 + G12 derated 50 % | 44.1 % |
| S7 | Transformers T0/T1 destroyed (unrepairable) + L7 + G12 derated | 49.5 % |

Hybrid ML vs the AC-only reference (critical load is restored first in both):

| Scenario | Final served | Critical | 6 / 24 / 72 h | AC solves (hybrid / AC-only) | Reduction | Speedup | ENS vs AC-only |
|---|---|---|---|---|---|---|---|
| S1 | 100.0 % | 100 % | 97 / 100 / 100 % | 97 / 963 | 90 % | 5.6x | +45.9 % |
| S2 | 100.0 % | 100 % | 100 / 100 / 100 % | 41 / 149 | 72 % | 2.2x | +0.0 % |
| S3 | 99.5 % | 100 % | 65 / 65 / 100 % | 51 / 330 | 84 % | 4.0x | +0.2 % |
| S4 | 100.0 % | 100 % | 98 / 100 / 100 % | 32 / 53 | 40 % | 1.3x | +0.1 % |
| S5 | 99.5 % | 100 % | 77 / 100 / 100 % | 52 / 368 | 86 % | 4.8x | +7.7 % |
| S6 | 99.5 % | 100 % | 44 / 44 / 44 % | 124 / 765 | 84 % | 3.6x | -19.9 % |
| S7 | 98.5 % | 100 % | 80 / 98 / 98 % | 122 / 441 | 72 % | 1.9x | -20.8 % |

Honest reading:
- The surrogate reproduces AC-only plan quality at **60-90 % fewer power flows**.
- **Critical feeders reach 100 % in every scenario**, typically within the first hour.
- **S7 never reaches 100 %**: the destroyed transformers leave ~19 MW unserved, and the plan says so.
- **Greedy is not optimal**: in S7 the AC-only reference traps itself by taking the single
  largest load early (+188 MW), exhausting voltage and capacity margin, and stalls at 82 %;
  the ML and priority orderings reach 98.5 %. In S6 the AC-only reference also ends below the others.
  This is a property of one-step-lookahead greedy search, and a motivation for the learned
  sequential policy planned for Phase 3.
- Simple priority rules remain competitive; the ML contribution is computational.

---

# 14. IEEE PES TR-135 insights → design

| TR-135 | Insight | Implementation |
|---|---|---|
| §2.2 | primary damaged vs secondary tripped lines; overload cascades | damaged/tripped states; protection cascade |
| §2.2 | ML for fast evaluation; boosted trees for fixed topology, GNN for varying | XGBoost surrogate; GNN in Phase 3 |
| §2.2 | AI to sequence restoration and minimise downtime | event-driven engine, ENS |
| §3.1, §4 | data scarcity → simulated data; poor extrapolation | seeded ensemble, split by scenario |
| §3.4 | black-start units and cranking paths first; voltage checks | black-start filter, PJM-style baseline, AC gate |
| §4 | safety, interpretability, trust | physics gate on every action, per-step rationale |

---

# 15. Software architecture

```text
powerSystem_sim/
├── backend/
│   ├── config.py               parameters with SOURCE / ASSUMPTION tags
│   ├── provenance.py           SOURCES.json manifest
│   ├── networks/               pglib.py (model), reliability.py (RTS-GMLC)
│   ├── simulation/             contingency, powerflow, cascade, emergency, damage
│   ├── topology/               graph.py (islands), layout.py (positions, snapshots)
│   ├── metrics/                state.py
│   ├── restoration/            actions (cold-load pickup), verification (gate, tier), policies, engine
│   ├── ml/                     features, dataset, train, surrogate
│   ├── validation/             crosscheck.py (V1–V4)
│   ├── reporting/              pipeline, charts, html
│   └── api/routes.py           FastAPI
├── scenarios/                  S1–S7 contingency lists (S7 has unrepairable damage)
├── data/                       grid/, reliability/, ml/, models/, validation/, SOURCES.json
├── scripts/                    fetch_data, validate_grid, generate_dataset,
│                               train_surrogate, run_demo
├── tests/                      pytest (16 tests)
└── outputs/                    generated results, reports, index.html
grid-restoration-ui/            React + Vite dashboard
```

**API**

| Method | Path | Purpose |
|---|---|---|
| GET | `/overview` | network, healthy state, scenarios, validation, ML summary, config |
| GET | `/network` | fixed layout positions, healthy snapshot, element catalog |
| GET | `/scenarios`, `/scenarios/{id}` | scenario list / contract |
| POST | `/scenarios/{id}/simulate` | damaged state only |
| GET | `/scenarios/{id}/candidates` | first decision: candidates, filters, ML vs AC |
| GET | `/scenarios/{id}/results` | all policies, plans, comparison (cached) |
| POST | `/scenarios/custom` | run a pasted contingency list |
| GET | `/validation`, `/ml/metrics`, `/sources` | credibility data |
| GET | `/export/{id}/{file}` | CSV / PNG downloads |

**Dashboard tabs**: 1 Contingency & damage · 2 Restoration plan (playback, step
rationale, score breakdown, rejections, crews, candidate ranking) · 3 Policy
comparison · 4 Validation, data & ML.

---

# 16. Running

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python powerSystem_sim/scripts/validate_grid.py
.venv/bin/python powerSystem_sim/scripts/generate_dataset.py     # ~10 min
.venv/bin/python powerSystem_sim/scripts/train_surrogate.py
.venv/bin/python powerSystem_sim/scripts/run_demo.py             # S1–S7 + outputs/index.html
.venv/bin/python -m pytest powerSystem_sim/tests

.venv/bin/python -m uvicorn backend.api.routes:app --app-dir powerSystem_sim --port 8000
cd grid-restoration-ui && npm install && npm run dev             # http://localhost:5173
```

---

# 17. Assumptions and limitations

Documented assumptions (`config.py`, `SOURCES.json`):
- cascade trip threshold 120 %; VOLL 5,000 $/MWh (ordering only)
- load priority classes (3 = critical, 2 = important, 1 = normal) and their score weights
- cold-load inrush 1.5x for de-energized feeders; 5 % operating reserve held when picking up load
- 3 repair crews; 0.25 h per switching operation; flooded substation 72 h
- gas units black-start capable
- cranking-path curtailment ≤ 20 MW
- score weights hand-set (sensitivity to be re-run on the current model)

Limitations:
- quasi-steady-state only: no transient, rotor-angle or frequency dynamics
- repair durations are RTS-GMLC class medians, not component-specific
- Kerala mapping onto IEEE-57 is illustrative
- greedy sequencing; **no optimality claim** (exhaustive optimality-gap search not implemented)
- the protection cascade does not trigger in S1–S7 (OPF-dispatched base loading ≤ 75 %)
- cold-load pickup is a flat multiplier, not a decaying profile; priority classes are illustrative
- two PFΔ near-collapse instances do not converge with Newton-Raphson
- transformer repair defaults to the RTS-GMLC replacement duration (768 h, 32 days), which
  stretches the timeline of S2 and S6; a mobile-transformer override is proposed (§18)
- greedy one-step lookahead can trap itself: in S7 the AC-only reference stalls at 82 % after
  taking the largest load first, while the ML and priority orderings reach 98.5 %

---

# 18. Next steps

**Before / after the Phase 2 review**
- transformer repair time: keep 768 h (RTS-GMLC replacement) as the default, but give S2/S6 an
  explicit `repair_h` for a mobile/spare transformer (~96 h, documented assumption) so the
  timeline reflects days, not weeks; S7 keeps the unrepairable case (pending decision)
- re-run the score-weight sensitivity sweep on the current model
- repair-time uncertainty: sample around RTS-GMLC medians and report the spread of time-to-restore
- plug the flood pipeline's block-4 output into `POST /scenarios/custom`
- exhaustive or MILP search on small scenarios to report an optimality gap
- confidence-aware Top-K (larger K when predicted feasibility is uncertain)
- avoid greedy traps with a short lookahead (2-step or beam search) on the load-pickup order

**Phase 3 (Semester 8)**
- DRL policy using this engine as the environment and `ac_only` / `priority_pjm` as baselines
- GNN surrogate and cross-topology tests (IEEE-14 / 30 / 118 from PGLib)
- robustness to noisy flood masks, wrong exposure and missing asset data
- frequency / dynamic checks for black-start and island synchronization

---

# 19. Definition

> A physics-verified restoration planner that converts a flood contingency list
> into a sequential restoration plan on a validated IEEE 57-bus benchmark. Damage,
> cascades and emergency load shedding are simulated with AC power flow and OPF;
> critical feeders are restored first, load is picked up within cold-load and
> capacity limits, candidate actions are ranked by an ML surrogate or baseline
> rules, and every committed action passes an AC power-flow feasibility gate.
> Repair crews and switching are sequenced in time, and the plan reports what is
> restored, for whom, and by when — including load that cannot be restored.
