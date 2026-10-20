# End-to-End Pipeline Reference

Companion to the Excalidraw pipeline deck. Every number here was read from the
running system on 2026-10-21, not from memory.

Stack: FastAPI backend `:8001` (pandapower AC) + Next.js frontend `:3000`.

---

## 0. The one idea

Two halves that never touch physically, joined by exactly one number.

```
REAL KERALA (KSEB + NRSC)              IEEE-57 (the solver)
  which feeders flooded                  bus voltages
  feeder names, codes, kV, km            line flows, loading %
  coordinates, flood overlap             load served MW
                                         restoration sequencing
  CANNOT be solved:                      CAN be solved:
  no loads, no dispatch                  has R, X, B, loads, generators
             |                                      |
             +--------- X = 0.0173 pu --------------+
                   (series reactance - the only
                    physical quantity that crosses)
```

An arrow like `Madakkathara-Kozhikode I -> L51_C1` is **not** an equivalence.
It says: this real feeder's outage is being *stood in for* by this benchmark line.

---

## 1. Stage-by-stage, with real counts

| # | Stage | Layer | Kerala Aug 2026 | Wayanad Jul 2024 |
|---|---|---|---|---|
| 1 | Flood evidence (Sentinel-1 SAR) | REAL | 544 polygons | 799 = 312 + 487, unioned |
| 2 | Asset extraction (bbox) | REAL | 895 assets | 65 assets |
| 3 | Geometric intersection | REAL | 54 exposed | 38 exposed |
| 4 | Corridor grouping | REAL | 5 corridors = 10 lines | 1 corridor = 2 lines |
| 5 | Criticality scoring | PROXY | 65 IEEE-57 lines -> low/med/high | same |
| 6 | Impedance target (CEA) | **BRIDGE** | per corridor | X = 0.018450 pu |
| 7 | Proxy pairing + split | PROXY | N candidates | N candidates |
| 8 | Ensemble + AC solve | PROXY | P10/P50/P90 | P10/P50/P90 |
| 9 | Restoration + playback | MIXED | field tasks + switching | 10 substations as field tasks |

### Exposure breakdown

**Kerala Aug 2026** — 54 exposed: 35 transmission, 8 sub-transmission, 11 distribution, **0 substations**.

**Wayanad Jul 2024** — 38 exposed:

| Role | Count |
|---|---|
| transmission_line | 15 |
| sub_transmission_line | 6 |
| distribution_line | 7 |
| **substation** | **10** |
| **total** | **38** |

So the two UI panels mean different things:
- *Flood-exposed Substations (10)* = the nodes, which become **field tasks**
- *Flood-exposed, no parallel partner (26)* = 28 exposed **lines** minus the 2 in the corridor

10 + 26 + 2 = 38. Nothing double-counted.

### The corridor rule

> Strip the Roman numeral (`" I"` / `" No.II"`). If **two or more circuits sharing that
> base name are both flood-exposed**, they form a corridor and `scenario_eligible = true`.

One circuit out is N-1 and the grid is built to survive it. Flooding is one of the few
hazards that reliably takes **both**, because the circuits share a right-of-way.

Kerala's 5 corridors: Madakkathara-Kozhikode (400 kV), Mysore-Kozhikkode (400 kV),
Thirunelveli-Kottayam GIS Pgcil (400 kV), Punnapra-Edathua (110 kV),
Thiruvalla-Mavelikkara (66 kV).

---

## 2. Criticality scoring (inside IEEE-57 only)

```
0.35 x loading  +  0.30 x betweenness  +  0.20 x incident_load  +  0.15 x n1_impact
```

Min-max normalised, ranked over all 65 lines, cut into thirds.

**The MW trap.** `incident_load_mw` *is* a megawatt quantity — but it is read off
IEEE-57's own 42 loads (**1250.8 MW** total), which are published. Same for `loading`
(base-case flows), `n1_impact` (a real N-1 AC sweep) and `betweenness` (graph).
All four descriptors are IEEE-57 self-describing. Kerala appears nowhere in the score.

---

## 3. The impedance channel (the bridge)

CEA publishes line constants **per unit / km / circuit at 100 MVA base** — the same
base the IEEE-57 PGLib case uses. No rebasing needed.

```
X_pu = x_pu_per_km[voltage class] x length_km
```

| kV | Conductor | R pu/km | X pu/km | B pu/km | CEA row |
|---|---|---|---|---|---|
| 400 | Twin ACSR Moose | 1.800e-5 | 1.923e-4 | 6.020e-3 | published |
| 320 | Twin ACSR Moose | 1.800e-5 | 1.923e-4 | 6.020e-3 | rescaled from 400 |
| 220 | ACSR Zebra | 1.416e-4 | 8.227e-4 | 1.407e-3 | published |
| 132 | ACSR Panther | 7.823e-4 | 2.323e-3 | 4.950e-4 | published |
| 110 | ACSR Panther | 1.127e-3 | 3.345e-3 | 3.438e-4 | rescaled from 132 |
| 66 | ACSR Dog | 6.299e-3 | 1.024e-2 | 1.242e-4 | published |
| 33 | ACSR Dog | 2.520e-2 | 4.096e-2 | 3.105e-5 | rescaled from 66 |

Rescaling rule: `(kV_published / kV_target)^2` — the per-unit base change for the same
conductor at a different base voltage. Flagged `cea_derived: true` everywhere.

### Worked examples (verified)

| Feeder | kV | km | X (pu) |
|---|---|---|---|
| Madakkathara-Kozhikode I | 400 | 90.0 | 0.017307 |
| Madakkathara-Kozhikode II | 400 | 90.0 | 0.017299 |
| Mysore-Kozhikkode No. I | 400 | 95.9 | 0.018442 |
| Mysore-Kozhikkode No. II | 400 | 96.0 | 0.018459 |
| Thirunelveli-Kottayam II | 400 | 126.3 | 0.024287 |
| Punnapra-Edathua | 110 | 15.7 | 0.052518 *(rescaled)* |
| Thiruvalla-Mavelikkara | 66 | 19.8 | 0.202752 |

IEEE-57's own 65 lines: X min **0.0152**, median **0.1080**, max **1.2300** pu.

Live exhibit: `http://localhost:3000/exhibit/cea` — interactive kV + km -> X derivation.
API: `GET /cea/line-constants`.

---

## 4. Double-circuit split

### The problem
117 candidate pairs in IEEE-57: **116 adjacent_shared_bus, 1 parallel** (L31+L32 at
X = 1.206 pu, ~70x any Kerala 400 kV corridor). Promoting it was tried and reverted
(mean |dX| regressed 0.0301 -> 0.1441).

### The fix
Split line k into two parallel circuits, each `2Z` and `B/2`:

```
(2Z . 2Z) / (2Z + 2Z) = Z          B/2 + B/2 = B
```

Identical pi-equivalent -> base case unchanged. Per-circuit reactance is `2 X_k`.
Thermal rating halved per circuit (corridor capacity preserved); each circuit keeps the
full repair MTTR, since a flood takes both.

| Corridor | kV | adjacent-pair | split |
|---|---|---|---|
| Madakkathara-Kozhikode | 400 | 107% | **76%** |
| Mysore-Kozhikkode | 400 | - | **65%** |
| Punnapra-Edathua | 110 | - | **7%** |
| Thiruvalla-Mavelikkara | 66 | - | **0%** |

Better on both axes: correct topology **and** closer reactance.

Implementation: `backend/networks/double_circuit.py`, applied via
`load_network(split_line=k)`, carried on the scenario as `network_augmentation` so
`simulate_damage` rebuilds the identical network before applying damage.

---

## 5. Selection

```python
stratum = ("low","medium","high")[index % 3]      # rotate
pool    = shuffle(stratum, seed)                  # reproducible
pool.sort(key=lambda c: abs(c["mean_x_pu"] - target_x_pu))
pick    = pool[counters[stratum] % len(pool)]     # round-robin
```

`N` is just `ensemble_size` (default 10) — not a property of the flood.
Each card is the best reactance match **within its own criticality third**, not globally.
Taking the global top-N would give N near-identical runs and a meaningless P10/P90.

### Wayanad, target X = 0.018450 pu

| Candidate | Stratum | Proxy X | dX | dX/target |
|---|---|---|---|---|
| L51 + L65 | LOW | 0.0466 | 0.0282 | 153% (REP) |
| L29 + L65 | MEDIUM | 0.0304 | 0.0120 | 65% (best match) |
| L46 + L65 | HIGH | 0.0590 | 0.0406 | 220% |
| L0 + L65 | LOW | 0.0560 | 0.0376 | 204% |
| L7 + L65 | HIGH | 0.1010 | 0.0826 | 447% |

**REP is not BEST MATCH.** `_representative_index` picks the run closest to the
*median outcome* across `(initial_served_pct, ens_mwh, time_to_90_pct_h,
final_served_pct)`. Best match is minimum |dX|. Two different questions; they land on
different cards. Expect this in review.

**Floor for 400 kV:** best achievable is 65%, because IEEE-57's lowest X is 0.0152 so the
lowest per-circuit X is 0.0304 against a target of ~0.0185. No line is short enough.

---

## 6. Damage profiles (now physically distinct)

| Profile | Corridor state | Result (kerala_nrsc_aug_2026, N=6) |
|---|---|---|
| conservative | circuit 1 out | no load lost — the parallel circuit carries it |
| expected | one out, one derated 30% (A/B mirrored) | no load lost |
| severe | **both circuits out** | served p10 96.19% / p50 99.84% / p90 100% |
| | | ENS p10 0 / p50 5.32 / p90 200.9 MWh |

That only `severe` loses load is physically correct for a double circuit, and is a
result the old series-adjacent mapping could not produce.

---

## 7. Restoration engine

Event-driven simulated clock:
1. Advance to next event
2. Free crews that finished
3. Dispatch crews in policy order
4. XGBoost ranks switching candidates
5. **AC-verify every committed action** — nothing switchable means the clock jumps to
   the next repair completion

### Constants (all in `provenance.ASSUMPTIONS` -> `data/SOURCES.json`)

| Parameter | Value | Source |
|---|---|---|
| Line repair MTTR | 11.0 h | RTS-GMLC `branch.csv` |
| `SWITCHING_TIME_H` | 0.25 h | assumption |
| `REPAIR_CREWS` | 3 | assumption |
| `CASCADE_TRIP_PCT` | 120% | branch protection |
| `VOLL_PER_MWH` | 5000 | ordering only |
| `COLD_LOAD_MULTIPLIER` | 1.5 | cold-load inrush |
| `ISLAND_RESERVE_FRACTION` | 0.05 | operating reserve |
| `SUBSTATION_RESTORE_H` | 72.0 h | dewatering + inspection |

### Substation field tasks, by voltage class

`SUBSTATION_RESTORE_KV_FRACTION = {220: 1.0, 110: 0.5, 66: 0.333, 33: 0.167}`

| Class | Hours |
|---|---|
| 400 / 220 kV | 72.0 |
| 110 kV | 36.0 |
| 66 kV | 24.0 |
| 33 kV | 12.0 |

### How Duration decomposes — read this before quoting it

```
line repair MTTR          11.00 h
2 switching ops x 0.25     0.50 h
                          -------
                          11.50 h
```

Duration is dominated by an **input constant**, not by optimisation. Do not present it
as evidence the planner works. **ENS is where the planner shows up.**

---

## 8. Validation — V1 to V5, all passing

`GET /validation` — runtime 66.9 s, 0 failed, 0 unavailable.

| Check | What it proves | Result |
|---|---|---|
| V1 | Our solver is not inventing an operating point | pandapower vs PYPOWER, max dV = **2.46e-12 pu** |
| V2 | Dispatch matches the published number | 37589.34 vs 37589.0 USD/h, rel err **9.02e-06** |
| V3 | Contingency machinery agrees independently | 80 outages, 79/80 agreement, max dV = **8.02e-08 pu** |
| V4 | Agreement with a peer-reviewed external set | PF-Delta n-1 299/300, n-2 299/300 within 1e-3 pu |
| V5 | The augmentation is electrically inert | 65/65 splits, max dV = **8.44e-15 pu**, 0 failures |

### V5 detail

| Quantity | Worst over all 65 splits |
|---|---|
| max abs dV | 8.44e-15 pu |
| max abs d angle | 2.06e-13 deg |
| max abs dP on untouched branches | 1.61e-12 MW |
| circuit flows summing to original | within 1e-9 MW |

### A leniency that was fixed

`all_passed` used `passed is not False`, so a check that **could not run**
(`passed = None`, missing data) silently counted as a pass. V4's PF-Delta archive is not
committed, so a fresh checkout reported it unavailable while still claiming "all passed".
Runs now report `unavailable` and `failed` separately; `all_passed` requires both empty.

---

## 9. ML surrogate (hybrid_ml policy)

### Dataset
26,203 samples / 233 scenarios / 47 features / feasible rate 0.640.
Split: **GroupShuffleSplit by scenario** 80/20 (186 train / 47 test) — no leakage.
Train time 21.9 s.

### Regression (XGBoost, held-out scenarios)

| Target | R2 | MAE | RMSE |
|---|---|---|---|
| max line loading % | **0.981** | 0.676 | 2.264 |
| post-action Vmin (pu) | **0.911** | 0.00466 | 0.01729 |
| delta served load MW | 0.782 | 1.395 | 28.62 |
| score S(a) | **0.214** | 0.0206 | 0.0990 |

S(a) is a hand-weighted composite — the weakest head. Say so before you are asked.

### Feasibility classifier

accuracy 0.869 / precision 0.879 / recall 0.915 / F1 0.897 / ROC-AUC 0.913

**`unsafe_rate_of_predicted_feasible = 0.1206`** — 383 actions the model called safe
were not. This is exactly why every committed action is AC-verified. 1 in 8 ML-approved
actions would have violated physics. **The model ranks; it never decides.**

### Why a surrogate at all — latency

| | |
|---|---|
| Full AC power flow | 18.02 ms per candidate -> 50 candidates = 901 ms |
| XGBoost surrogate | 0.47 ms per 50 candidates |
| speedup at the ranking step | ~1,900x |

Ranking quality: top-1 agreement 0.630, best-in-top-5 0.893.

### Top features driving S(a)

`added_load_mw` 0.267, `cold_load_mw` 0.159, `headroom_mw` 0.147,
`headroom_margin_mw` 0.099, `island_headroom_mw` 0.089.

Sensible: the model learned that pickup size vs available headroom is what matters.

---

## 10. Reading the metrics

| Metric | How it is built | What it tells you |
|---|---|---|
| Initial served % | MW supplied at t=0 / total | severity at impact |
| **ENS (MWh)** | integral of (total - served) dt | **rank scenarios by this** |
| Duration (h) | clock time of the last step | mostly an input constant |
| Vmin (pu) | weakest bus voltage | < 0.95 = violation |
| Max loading % | hottest branch vs rating | -> 100% = trip risk |

### Ordinal, not absolute

| Reads across to Kerala | Does **not** read across |
|---|---|
| which corridor is worse than which | how many MW Kerala loses |
| restoration step ordering | ENS in Kerala MWh |
| whether a violation appears | Kerala bus voltages |
| relative severity ranking | absolute customer-hours |

> Q: "Is ENS 13.18 MWh Kerala's energy-not-served?"
> A: **No.** It ranks scenarios; it does not measure Kerala. Say this before they ask.

### The ensemble is skewed, and that is the finding

In a 30-run batch: 22 runs had ENS = 0, one run had ENS = 5184 MWh. P50 = 0 is true and
useless. The decision content is in the **tail** — same flood, outcomes from nothing to
69% load lost depending on where the corridor sits electrically. That spread *is* the
proxy uncertainty, honestly expressed.

---

## 11. Data sources (all in `data/SOURCES.json` with sha256)

| Dataset | Role | Licence |
|---|---|---|
| PGLib-OPF v23.07 `case57` | IEEE-57 network model | CC-BY 4.0 |
| PGLib `BASELINE.md` | published AC-OPF objective | CC-BY 4.0 |
| RTS-GMLC `branch.csv` / `gen.csv` | repair durations, MTTR | GridMod |
| PF-Delta (NeurIPS 2025) | solved N-1 / N-2 instances | CC-BY 4.0 |
| KSEB PSE Grid Map v3.2 | 620 substations, 926 feeders | pse.kseb.in |
| CEA Transmission Planning 2023 | line constants pu/km | CEA |
| IEEE PES TR-135 | methodological basis | IEEE |

**Correction kept on record:** `generating_stations.geojson` has
`Class, Code, Group, Location, Owner, Status, Type` — **no `capacity_mw`, no `name`**.
No file in the KSEB PSE layer carries any MW quantity.

---

## 12. Limitations

1. **No Kerala loads -> no Kerala power flow.** Every MW figure is IEEE-57's.
2. **Reactance is one scalar.** Matching X does not match bus loads, backing generation
   or local redundancy — and those drive ENS harder.
3. **Exposure is not failure.** A tower standing in water may keep running.
4. **400 kV corridors cannot be matched closely.** Best achievable 65%.
5. **Duration is dominated by a constant; S(a) R2 is 0.214.** Lead with ENS, loading, Vmin.

## 13. The unlock

One data-sharing agreement for **per-substation peak demand** would make the KSEB
topology solvable and retire IEEE-57 entirely. Line impedances are already in hand;
dispatch could be approximated from SLDC generation mix. Demand is the one
irreplaceable missing input.

## 14. What to say

> "The geometric and electrical layers of the KSEB network are publicly recoverable, and
> I recover them. CEA standard line constants times KSEB feeder lengths give per-unit
> impedance on the same 100 MVA base IEEE-57 uses. That drives proxy selection, and with
> the equivalence-preserving double-circuit split it matches both reactance and pair
> topology. What remains unpublished is per-bus demand and generation dispatch. Without
> those, no power flow on the Kerala topology is solvable at any accuracy."

**Never say "KSEB data is not available."** It is too strong and it is false. An examiner
who knows the CEA manual exists will push straight through it.

**Precedent:** TAMU states outright that their synthetic grids have no relation to the
actual grid in their geographic location. The Hawaii Synthetic Grid (37 bus) does exactly
this — real footprint, synthesised interior. Your impedances are *derived*, not synthesised.

---

## 15. Live screens worth capturing

| Screen | URL | Shows |
|---|---|---|
| Event dashboard | `/events/kerala_nrsc_aug_2026` | flood union, exposed assets, corridor chips |
| Impedance panel | same, after Generate | target X, proxy X, dX, pair relation, CEA rows |
| Proxy AC map | same, right column | IEEE-57 with the split corridor bowed apart |
| Candidate grid | same | stratum rotation and per-card X / dX |
| CEA exhibit | `/exhibit/cea` | constants table + live derivation |
| Validation | `:8001/validation` | V1-V5 JSON |
| ML metrics | `:8001/ml/metrics` | full surrogate report |
