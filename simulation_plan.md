# IEEE Power-System Simulation & Restoration Platform
## Complete System Development Plan

---

# 1. Project Scope

This module is a standalone **power-system simulation and restoration platform**.

The core platform will use:

- Python
- pandapower
- IEEE benchmark power-system models
- NetworkX where required for topology analysis
- A software-based user interface/dashboard

The primary benchmark for development will be the **IEEE 57-bus system**.

The system should perform actual electrical calculations using pandapower. It must not simulate recovery using fake numbers, predefined animations, or visual-only state changes.

---

# 2. Main Objective

The main objective is to develop a system that can:

1. Load a standard IEEE power-system model.
2. Establish and analyze its healthy operating state.
3. Allow the user to introduce electrical disturbances/outages.
4. Simulate the actual post-contingency electrical state.
5. Determine the severity and electrical consequences of the disturbance.
6. Identify possible restoration actions.
7. Test candidate restoration actions using actual power-flow calculations.
8. Select an effective restoration sequence.
9. Apply restoration actions sequentially.
10. Show how the network electrically recovers over time/steps.
11. Quantitatively evaluate the quality of the restoration process.

The overall concept is:

```text
Healthy Power Network
        ↓
Electrical Contingency
        ↓
Post-Contingency Simulation
        ↓
Electrical Impact Assessment
        ↓
Candidate Restoration Actions
        ↓
Candidate Evaluation
        ↓
Best Restoration Action
        ↓
Apply Restoration
        ↓
Re-run Power Flow
        ↓
Updated Network State
        ↓
Next Restoration Action
        ↓
...
        ↓
Recovered Network
```

---

# 3. Primary IEEE Network

## 3.1 IEEE 57-Bus System

The primary network for the project will be the IEEE 57-bus benchmark.

The reason for selecting IEEE 57 is that it provides a reasonable balance between:

- network complexity
- number of components
- computational cost
- availability as a standard benchmark
- suitability for repeated power-flow simulations
- suitability for testing restoration strategies

It is more complex than small systems such as IEEE 14-bus while remaining manageable for an undergraduate project.

The IEEE 57-bus network should be loaded from the standard pandapower network definition rather than manually recreating the system.

Example:

```python
import pandapower as pp
import pandapower.networks as pn

net = pn.case57()
```

The exact network data should come from the pandapower benchmark implementation.

---

# 4. Future Network Extensibility

Although IEEE 57 is the primary system, the software should ideally be designed so that the network model is not hard-coded throughout the application.

The architecture should allow future support for other standard networks.

For example:

```text
Network Selection
       ↓
┌─────────────────────┐
│ IEEE 57             │
│ IEEE 14             │
│ IEEE 118            │
│ Other supported case│
└─────────────────────┘
       ↓
Generic Simulation Engine
```

However, development and evaluation should initially focus on IEEE 57.

If another benchmark such as an "IEEE 32-bus" system is considered, the exact benchmark should first be verified because different IEEE distribution-system test cases are commonly referred to by different names.

---

# 5. System Architecture

The software should be divided into logical modules.

```text
                         USER INTERFACE
                              │
             ┌────────────────┼────────────────┐
             ↓                ↓                ↓
       Network Selection   Contingency      Restoration
                           Configuration      Control
             │                │                │
             └────────────────┼────────────────┘
                              ↓
                       SIMULATION ENGINE
                              │
                 ┌────────────┴────────────┐
                 ↓                         ↓
          Pandapower Engine          Topology Engine
                 │                         │
                 ↓                         ↓
           AC Power Flow             NetworkX /
           Calculations              pandapower topology
                 │                         │
                 └────────────┬────────────┘
                              ↓
                    IMPACT ASSESSMENT
                              │
                              ↓
                    RESTORATION PLANNER
                              │
                  ┌───────────┴───────────┐
                  ↓                       ↓
          Candidate Generation      Constraint Checking
                  │                       │
                  └───────────┬───────────┘
                              ↓
                     Candidate Evaluation
                              │
                              ↓
                    Restoration Selection
                              │
                              ↓
                   Sequential Restoration
                              │
                              ↓
                       RECOVERY METRICS
                              │
                              ↓
                         DASHBOARD
```

---

# 6. Simulation Lifecycle

The complete simulation consists of several states.

## State 1 — Network Loaded

The user selects a benchmark network.

Example:

```text
Selected Network:
IEEE 57-Bus
```

The application loads the corresponding pandapower network.

---

## State 2 — Healthy Network

The original network is treated as the baseline.

An AC power flow is executed.

```python
pp.runpp(net)
```

The simulation must confirm that the base case is valid and converges.

The system stores the healthy-state metrics.

---

## State 3 — Contingency Created

The user introduces one or more electrical disturbances.

Examples:

- line outage
- transformer outage
- generator outage
- bus outage
- multiple simultaneous outages

The selected components are taken out of service in the actual pandapower network.

---

## State 4 — Post-Contingency Network

The modified network is simulated again.

The system determines:

- whether the power flow converges
- how much load remains supplied
- which buses remain energized
- whether voltage violations occur
- whether lines are overloaded
- whether transformers are overloaded
- whether generation is sufficient
- whether islands have formed

---

## State 5 — Impact Assessment

The system compares the post-contingency condition with the healthy baseline.

This produces an electrical impact report.

Example:

```text
Healthy State
-------------
Load Served:          100%
Energized Buses:       57
Minimum Voltage:       0.97 pu
Maximum Line Loading:  82%

Post-Contingency
----------------
Load Served:           64%
Energized Buses:       46
Minimum Voltage:       0.89 pu
Maximum Line Loading: 117%

Impact
------
Load Lost:             36%
Buses Disconnected:    11
Voltage Violations:     X
Overloaded Elements:    X
```

The actual values must always be calculated from the simulation.

---

# 7. Contingency Module

The contingency module is responsible for creating disturbances.

## 7.1 Line Outage

A transmission line can be taken out of service.

Conceptually:

```python
net.line.at[line_id, "in_service"] = False
```

The system should then rerun the power flow.

The user interface should allow the user to select the line.

Example:

```text
Component Type:
[ Transmission Line ]

Component:
[ Line 12 ]

Action:
[ Apply Outage ]
```

---

# 8. Transformer Outage

The user can select a transformer and remove it from service.

Conceptually:

```python
net.trafo.at[trafo_id, "in_service"] = False
```

The resulting network is then simulated again.

The system should determine whether:

- alternative paths exist
- connected loads remain supplied
- voltage conditions change
- other transformers become overloaded
- the network remains feasible

---

# 9. Generator Outage

A generator can be disconnected.

The system should then evaluate:

- generation loss
- remaining generation availability
- changes in power flow
- voltage changes
- possible overloads
- load curtailment if applicable
- convergence

An important consideration is how the slack/external grid is modeled.

A generator outage does not automatically mean that the entire network becomes blacked out. The remaining generation and network configuration determine the resulting condition.

---

# 10. Bus Outage

Bus outages should also be supported.

However, this requires more careful handling than simply changing one value because a bus can have multiple connected elements:

```text
Bus
 ├── Lines
 ├── Transformer
 ├── Generator
 ├── Load
 └── Other connected elements
```

The implementation must define exactly what happens to connected elements when the bus becomes unavailable.

The behavior should be consistent and documented.

---

# 11. Multiple-Component Contingency

The system should support multiple simultaneous outages.

For example:

```text
Contingency:

Line 12       → Out
Line 27       → Out
Transformer 4 → Out
Generator 2   → Out
```

This is important because a severe event may affect several components simultaneously.

The system should treat this as one contingency scenario and calculate its combined electrical impact.

---

# 12. Optional Load Disturbances

A later version can support:

- load increase
- load decrease
- load disconnection

For example:

```text
Normal Load
     ↓
+20% Demand
     ↓
Run Power Flow
     ↓
Evaluate Voltage / Loading
```

This is optional and should not be implemented before the core outage functionality is stable.

---

# 13. Base-Case Simulation

Before every contingency scenario, the system should maintain a reference healthy network.

The healthy network should contain:

- original component status
- original load values
- original generator configuration
- original network topology

The base-case simulation should be run once and its results stored.

Important baseline parameters:

```text
Base Convergence
Base Load Served
Base Bus Voltages
Base Line Loading
Base Transformer Loading
Base Generator Output
Base Energized Buses
```

These values provide the reference for measuring disturbance severity.

---

# 14. Electrical Simulation Engine

The main electrical calculation engine is pandapower.

The simulation engine should be responsible for:

1. loading the network
2. modifying component states
3. running power flow
4. extracting results
5. checking constraints
6. returning structured simulation results

Conceptually:

```python
def run_simulation(net):
    pp.runpp(net)

    return {
        "bus_results": ...,
        "line_results": ...,
        "trafo_results": ...,
        "gen_results": ...,
        "load_results": ...
    }
```

The actual implementation can be structured into classes/modules rather than one large function.

---

# 15. Power-Flow Analysis

The core calculation is AC power flow.

The system should use pandapower's actual solver rather than approximating electrical behavior.

The power flow determines:

- voltage magnitude
- voltage angle
- active power flow
- reactive power flow
- line loading
- transformer loading
- generator operating point

The system should not assume that a component outage automatically means a complete blackout.

The resulting electrical state must be calculated.

---

# 16. Topology Analysis

The electrical simulation should be complemented by topology analysis.

NetworkX or pandapower topology functions can be used.

The topology engine answers questions such as:

- Which buses are connected?
- Which buses are isolated?
- Which loads are disconnected?
- Are there multiple islands?
- Which source buses can reach each island?
- Which failed component is separating a region from the rest of the network?

Example:

```text
                    Source
                      │
             ┌────────┴────────┐
             │                 │
           Bus A             Bus B
             │                 │
           Bus C             Bus D
             │
          OUTAGE
             │
           Bus E
             │
           Load
```

Topology analysis can identify that Bus E is disconnected.

However, topology alone does not determine whether the network is electrically healthy.

---

# 17. Topology vs Electrical Analysis

This distinction is important.

## NetworkX / Topology

Answers:

> "Are these components connected?"

## Pandapower

Answers:

> "Can this connected network actually operate electrically?"

For example:

```text
Connected Network
       ↓
Power Flow
       ↓
Low Voltage
       ↓
Electrically Unsafe
```

Therefore both analyses are required.

---

# 18. Handling Islands

A contingency may create islands.

For example:

```text
Main Grid
   │
   │
OUTAGE
   │
   └──── Island
          │
        Loads
```

The system should determine whether the island has:

- a valid source
- sufficient generation
- connected loads
- feasible power flow

An island without a source cannot simply be treated as a normal operating region.

The system should identify such conditions explicitly.

---

# 19. Power-Flow Non-Convergence

A failed power flow does not automatically mean:

> "The entire network is blacked out."

Non-convergence may result from:

- lack of generation
- island without a slack/source
- severe voltage problems
- impossible operating conditions
- invalid network configuration
- excessive loading

Therefore the system should diagnose the reason as far as practical.

The result should distinguish between:

```text
Converged / Electrically Feasible
```

and:

```text
Non-Converged / Requires Further Analysis
```

---

# 20. System State Classification

After the post-contingency simulation, classify the system state.

Possible categories:

```text
NORMAL
   ↓
DEGRADED
   ↓
PARTIAL BLACKOUT
   ↓
SEVERE FAILURE
```

The classification should be based on measurable criteria.

Possible indicators:

- percentage of load served
- number of energized buses
- voltage violations
- thermal overloads
- generation deficiency
- network islands
- power-flow convergence

Thresholds must be explicitly defined in the implementation.

---

# 21. Restoration Module

The restoration module begins after the contingency has been analyzed.

Input:

```text
Failed Components
+
Current Network State
+
Available Restoration Resources
```

Output:

```text
Prioritized Restoration Sequence
```

---

# 22. Restoration Candidate Generation

Suppose the failed components are:

```text
Line 12
Line 27
Transformer 4
```

The system generates possible actions:

```text
Action 1:
Restore Line 12

Action 2:
Restore Line 27

Action 3:
Restore Transformer 4
```

Additional combinations can eventually be considered.

For the first version, it is recommended to restore one component per step.

This keeps the problem manageable and makes the algorithm easier to understand and evaluate.

---

# 23. Candidate Restoration Evaluation

This is the core algorithmic part.

For each candidate:

```text
Current Network
       ↓
Copy Network
       ↓
Apply Candidate Restoration
       ↓
Run AC Power Flow
       ↓
Check Electrical Constraints
       ↓
Calculate Improvement
       ↓
Calculate Score
```

The candidate network is only temporary.

It should not modify the real current state until the candidate has been selected.

---

# 24. Why Candidate Simulation Is Necessary

Consider three failed lines:

```text
Line A
Line B
Line C
```

Restoring Line A may reconnect many buses.

Restoring Line B may reconnect only one load.

Restoring Line C may cause an existing line to become overloaded.

Therefore the system cannot decide based only on:

```text
"Which line is closest?"
```

or:

```text
"Which component has the smallest ID?"
```

Each candidate should be electrically simulated.

---

# 25. Restoration Scoring

A basic scoring mechanism can be:

```text
Score =
    w1 × Load Recovery
  + w2 × Energized Bus Recovery
  - w3 × Voltage Violation Penalty
  - w4 × Overload Penalty
```

Where:

### Load Recovery

How much additional load is supplied after the restoration.

```text
ΔP_served
```

### Energized Bus Recovery

How many additional buses become connected/energized.

```text
ΔN_energized
```

### Voltage Penalty

Penalty for voltage violations.

### Overload Penalty

Penalty for line/transformer overload.

The weights:

```text
w1
w2
w3
w4
```

can be tuned during experiments.

---

# 26. Constraint Checking

A restoration candidate should not be selected solely because it restores more load.

It should first satisfy electrical constraints.

Candidate evaluation:

```text
Candidate Action
       ↓
Power Flow Converges?
       │
       ├── NO → Reject / Penalize
       │
       ↓ YES
Voltage Limits Acceptable?
       │
       ├── NO → Reject / Penalize
       │
       ↓ YES
Thermal Limits Acceptable?
       │
       ├── NO → Reject / Penalize
       │
       ↓ YES
Generation Adequate?
       │
       ├── NO → Reject / Penalize
       │
       ↓ YES
Candidate Feasible
```

The exact limits should be documented.

---

# 27. Restoration Action Selection

After all candidate actions are evaluated:

```text
Candidate A → Score 0.73
Candidate B → Score 0.41
Candidate C → Score 0.86
```

The system selects:

```text
Candidate C
```

as the next restoration action.

It then commits that action to the current network.

---

# 28. Sequential Restoration

After selecting an action:

```text
Current State
     ↓
Restore Best Component
     ↓
Run AC Power Flow
     ↓
Measure New State
     ↓
Generate New Candidates
     ↓
Evaluate Candidates
     ↓
Select Next Action
```

This process repeats.

Example:

```text
T0
Contingency
↓
Network severely degraded

T1
Restore Line 12
↓
Load recovery

T2
Restore Transformer 4
↓
Further recovery

T3
Restore Line 27
↓
Further recovery

T4
Final recovered state
```

The actual sequence depends on the electrical simulation.

---

# 29. Restoration Stopping Conditions

The restoration process should stop when one of the following occurs:

### Condition 1 — Target Recovery Achieved

For example:

```text
Target Load Served ≥ 95%
```

and all required constraints are satisfied.

### Condition 2 — Full Recovery

All required components have been restored and the network returns to the target operating condition.

### Condition 3 — No Feasible Restoration

There are failed components but none of the available restoration actions produces a feasible improvement.

### Condition 4 — Maximum Restoration Steps

A predefined maximum number of actions is reached.

---

# 30. Restoration Time Model

The simulation is not intended to perform electromagnetic transient simulation.

Instead, it represents restoration using discrete time/steps.

For example:

```text
T0 = Contingency
T1 = Restoration Step 1
T2 = Restoration Step 2
T3 = Restoration Step 3
...
```

If restoration durations are later introduced:

```text
Component       Repair Time
----------------------------
Line 12          10 min
Transformer 4    20 min
Line 27          15 min
```

then the restoration process can be represented using actual time.

However, the initial implementation can use discrete restoration steps without detailed repair-time modeling.

---

# 31. Important Simulation Limitation

Pandapower is primarily being used here for **steady-state/quasi-static power-system analysis**.

Therefore, the project should not claim to perform:

- electromagnetic transient simulation
- generator rotor-angle transient simulation
- sub-second frequency dynamics
- protection-system transient behavior

The correct description is:

> Sequential or quasi-static AC power-flow-based restoration simulation.

This is sufficient for evaluating restoration decisions at the network operating-state level.

---

# 32. Black-Start Consideration

Restoration becomes more complicated if a region has lost all sources.

For example:

```text
Source
  X
  │
  X OUTAGE
  │
Island
  │
Loads
```

The island cannot simply restore a line and immediately operate normally if there is no available source.

Therefore the system should explicitly define restoration-source assumptions.

Possible implementation:

```text
Available Restoration Sources
        ↓
Black-Start / Restoration-Capable Sources
        ↓
Use as starting points for restoration
```

For the FYP, a simplified fixed set of restoration-capable sources can be used, provided the assumption is clearly documented.

---

# 33. Difference Between Failed and Restorable Components

A component being electrically out of service does not necessarily mean it can immediately be restored.

The simulation should distinguish between:

```text
Component Status
```

such as:

```text
Healthy
Failed
Under Repair
Restored
Unavailable
```

For the initial version, an outage can be treated as a repairable/restorable component.

Later, repair time and accessibility constraints can be introduced.

---

# 34. Simulation Data Model

Each simulation should maintain information about:

## Network

```text
network_id
network_name
```

## Components

```text
buses
lines
transformers
generators
loads
```

## Component Status

```text
in_service
failed
restored
```

## Simulation State

```text
timestamp / step
convergence
load_served
unsupplied_load
energized_buses
min_voltage
max_voltage
max_line_loading
max_transformer_loading
```

## Restoration

```text
candidate_actions
candidate_scores
selected_action
restoration_step
```

---

# 35. Simulation State Representation

A useful internal representation is:

```text
SimulationState
│
├── Network
│
├── Component Status
│
├── Electrical Results
│   ├── Bus Voltages
│   ├── Bus Angles
│   ├── Line Loading
│   ├── Transformer Loading
│   ├── Generator Output
│   └── Load Served
│
├── Topology Results
│   ├── Connected Components
│   ├── Islands
│   └── Disconnected Loads
│
└── Restoration State
    ├── Failed Components
    ├── Restored Components
    ├── Candidate Actions
    └── Current Step
```

---

# 36. Backend Architecture

A clean software architecture could be:

```text
backend/
│
├── networks/
│   ├── network_loader.py
│   └── network_registry.py
│
├── simulation/
│   ├── base_case.py
│   ├── power_flow.py
│   ├── contingency.py
│   └── results.py
│
├── topology/
│   └── topology_analysis.py
│
├── restoration/
│   ├── candidate_generator.py
│   ├── candidate_evaluator.py
│   ├── scoring.py
│   └── restoration_engine.py
│
├── metrics/
│   └── performance_metrics.py
│
└── api/
    └── routes.py
```

The exact folder structure can change, but the separation of responsibilities should remain.

---

# 37. Frontend / Dashboard Architecture

The frontend should communicate with the simulation backend.

Conceptually:

```text
Frontend
   │
   │ Request
   ↓
Backend API
   │
   ↓
Pandapower Simulation
   │
   ↓
Results
   │
   ↓
Backend API
   │
   ↓
Frontend Visualization
```

The frontend should never independently calculate electrical results.

The backend is the source of truth for simulation values.

---

# 38. Main Dashboard

The dashboard can contain four major areas.

## 38.1 Network Selection

```text
Network
[ IEEE 57-Bus ▼ ]

[ Load Network ]
```

---

## 38.2 Network Visualization

Display the network topology.

Components:

```text
Bus
Line
Transformer
Generator
Load
```

Component states can be represented visually:

```text
Normal
Failed
Restored
Disconnected
```

The visualization is only a representation of the actual backend network state.

---

## 38.3 Contingency Control

Example:

```text
Create Contingency

Type:
[ Line ▼ ]

Component:
[ Line 12 ▼ ]

[ Apply Outage ]
```

For multiple outages:

```text
Selected Components:

☑ Line 12
☑ Line 27
☑ Transformer 4
☐ Generator 2

[ Apply Contingency ]
```

---

## 38.4 Restoration Control

```text
Post-Contingency State

[ Analyze Impact ]

[ Generate Restoration Plan ]

[ Start Restoration ]
```

---

# 39. Electrical Results Panel

The dashboard should display actual simulation outputs.

Example:

```text
SYSTEM STATUS
──────────────────────────

Load Served       64.2 %
Unsupplied Load   447 MW

Min Voltage       0.89 pu
Max Line Loading  117 %

Energized Buses   46 / 57

Power Flow        CONVERGED
```

The displayed values must come from the current pandapower simulation.

---

# 40. Restoration Plan Panel

Example:

```text
RECOMMENDED RESTORATION

Step 1
Restore Line 12
Expected Load Recovery: +18%

Step 2
Restore Transformer 4
Expected Load Recovery: +14%

Step 3
Restore Line 27
Expected Load Recovery: +9%
```

The expected values should be calculated by evaluating the candidate network states.

---

# 41. Restoration Replay

The user should be able to replay the restoration process.

Example:

```text
[▶ Start] [Pause] [Next Step] [Reset]

Step: 2 / 4

Current Action:
Restore Transformer 4
```

After each step, the network visualization and metrics should update.

---

# 42. Recovery Graphs

The dashboard should include graphs showing how the system recovers.

## Load Served

```text
Load Served
100% |                         ●
 90% |                    ●
 80% |               ●
 70% |          ●
 60% |     ●
     +-------------------------
       T0  T1  T2  T3  T4
```

## Minimum Voltage

Show minimum bus voltage after each restoration step.

## Maximum Loading

Show maximum line/transformer loading.

## Energized Buses

Show the number of buses successfully energized.

---

# 43. Core Performance Metrics

The system should calculate:

## 43.1 Percentage Load Restored

```text
Load Restored (%) =
Restored Load / Total Load × 100
```

---

## 43.2 Unsupplied Load

```text
Unsupplied Load =
Total Demand - Served Load
```

---

## 43.3 Energized Bus Percentage

```text
Energized Bus (%) =
Energized Buses / Total Buses × 100
```

---

## 43.4 Minimum Voltage

```text
V_min = minimum bus voltage
```

---

## 43.5 Maximum Line Loading

```text
Loading_max =
maximum line loading percentage
```

---

## 43.6 Maximum Transformer Loading

```text
Trafo_loading_max =
maximum transformer loading percentage
```

---

## 43.7 Voltage Violations

Count buses outside the accepted voltage range.

---

## 43.8 Thermal Violations

Count lines/transformers exceeding their accepted loading limits.

---

## 43.9 Restoration Steps

Number of actions required to achieve the target recovery.

---

## 43.10 Restoration Time

If repair durations are implemented:

```text
Total Restoration Time =
sum of restoration durations
```

---

# 44. Research Component

The platform should not remain only a visualization tool.

The research component should be the **restoration decision strategy**.

The system should answer:

> Can an electrical-impact-aware restoration strategy recover the network more effectively than simple restoration strategies?

This gives the project an experimental component.

---

# 45. Baseline Restoration Strategies

At least two simple baselines should be implemented.

## Baseline 1 — Random Restoration

Failed components are restored in random order.

Purpose:

Provide a basic lower-performance reference.

---

## Baseline 2 — Fixed Sequential Restoration

Components are restored according to a fixed predefined order.

Purpose:

Provide a deterministic non-intelligent baseline.

---

## Optional Baseline 3 — Topology-Based

Prioritize components according to their effect on connectivity.

Purpose:

Compare electrical-aware restoration against purely topology-based restoration.

---

# 46. Proposed Restoration Strategy

The proposed strategy evaluates the electrical consequences of each possible restoration.

For every candidate:

```text
Restore Candidate
       ↓
Run AC Power Flow
       ↓
Calculate:
- load recovery
- voltage improvement
- energized buses
- loading
- feasibility
       ↓
Calculate Score
       ↓
Rank Candidate
```

This creates an **electrical-impact-aware restoration strategy**.

---

# 47. Experimental Procedure

For each contingency scenario:

```text
1. Load healthy IEEE 57 network.

2. Run base-case AC power flow.

3. Record baseline metrics.

4. Apply contingency.

5. Run post-contingency simulation.

6. Record damaged-state metrics.

7. Run restoration algorithm.

8. Generate restoration sequence.

9. Apply actions sequentially.

10. Run AC power flow after every action.

11. Record recovery metrics.

12. Compare with baseline restoration strategies.
```

---

# 48. Example Experiment

Suppose:

```text
Contingency:
Line 12
Line 27
Transformer 4
```

The system may produce:

```text
Initial State
-------------
Load Served = 100%

After Contingency
-----------------
Load Served = 55%

Candidate Evaluation
--------------------
Restore Line 12       → 72%
Restore Line 27       → 61%
Restore Transformer 4 → 68%
```

The algorithm selects:

```text
Restore Line 12
```

Then the network becomes:

```text
Load Served = 72%
```

The algorithm evaluates the remaining candidates again:

```text
Restore Line 27       → 79%
Restore Transformer 4 → 88%
```

It selects:

```text
Restore Transformer 4
```

Then:

```text
Load Served = 88%
```

Finally:

```text
Restore Line 27
```

and the system reaches:

```text
Load Served = 96%
```

The numbers above are purely illustrative.

The real system must calculate them using pandapower.

---

# 49. Why the Restoration Sequence Must Be Recalculated

The best restoration action at Step 1 may not be the best action at Step 2.

For example:

```text
Initial Network

Best Action:
Restore Line A
```

After restoring Line A:

```text
Updated Network

Best Action:
Restore Transformer B
```

This happens because the electrical topology and operating conditions change after every action.

Therefore the restoration planner should operate iteratively:

```text
Observe
  ↓
Evaluate
  ↓
Act
  ↓
Observe Again
  ↓
Evaluate Again
  ↓
Act Again
```

This is preferable to calculating the entire restoration sequence once without considering intermediate states.

---

# 50. Handling Restoration Constraints

Potential constraints include:

## Electrical Constraints

- voltage limits
- line thermal limits
- transformer thermal limits
- generation limits
- power-flow convergence

## Network Constraints

- component must exist
- component must be failed before restoration
- required connection must exist
- source availability

## Operational Constraints

Future versions can include:

- repair time
- crew availability
- accessibility
- repair priority
- restoration resources

The first implementation should focus primarily on electrical constraints.

---

# 51. Version 1 — Minimum Viable Simulation

The first working version should contain only:

```text
IEEE 57
    ↓
Healthy AC Power Flow
    ↓
Single Line Outage
    ↓
Post-Outage AC Power Flow
    ↓
Impact Metrics
    ↓
Restore Line
    ↓
AC Power Flow
    ↓
Recovery Metrics
```

This proves that the fundamental simulation pipeline works.

---

# 52. Version 2 — Multiple Contingencies

Add:

- transformer outage
- generator outage
- bus outage
- multiple component outage

The system becomes a general contingency simulator.

---

# 53. Version 3 — Automated Restoration

Add:

- candidate generation
- candidate simulation
- constraint checking
- scoring
- automatic action selection
- sequential restoration

This is where the project becomes a restoration decision-support system.

---

# 54. Version 4 — Interactive Dashboard

Connect the simulation engine to the frontend.

The user can:

```text
Select network
     ↓
Select outage
     ↓
Run simulation
     ↓
View impact
     ↓
Generate restoration
     ↓
Replay restoration
     ↓
View metrics
```

---

# 55. Version 5 — Research Evaluation

Implement:

- random restoration baseline
- fixed restoration baseline
- proposed restoration strategy
- multiple contingency scenarios
- performance comparison
- graphs/tables
- statistical evaluation if enough scenarios are available

---

# 56. Suggested Testing Scenarios

The project should create a library of repeatable test scenarios.

## Scenario A — Single Line Outage

```text
1 line failed
```

Purpose:

Test basic contingency handling.

---

## Scenario B — Transformer Outage

```text
1 transformer failed
```

Purpose:

Test transformer-related network impacts.

---

## Scenario C — Generator Outage

```text
1 generator failed
```

Purpose:

Test generation loss.

---

## Scenario D — Multiple Line Outage

```text
2–3 lines failed
```

Purpose:

Test larger network disruption.

---

## Scenario E — Mixed Contingency

```text
Line
+
Transformer
+
Generator
```

Purpose:

Test combined failure.

---

## Scenario F — Severe Multi-Component Contingency

Several components fail simultaneously.

Purpose:

Test the restoration algorithm under difficult conditions.

---

# 57. Expected Outputs

For every simulation, the system should generate:

## Before Contingency

```text
Healthy State
```

## After Contingency

```text
Damaged State
```

## Restoration Plan

```text
Step 1 → Component X
Step 2 → Component Y
Step 3 → Component Z
```

## After Each Step

```text
Electrical State
```

## Final

```text
Recovered State
```

---

# 58. Final Simulation Result

The final output should allow the user to clearly compare:

```text
             HEALTHY
                │
                │
                ▼
          CONTINGENCY
                │
                ▼
          DAMAGED STATE
                │
                ▼
        RESTORATION STEP 1
                │
                ▼
        RESTORATION STEP 2
                │
                ▼
        RESTORATION STEP 3
                │
                ▼
          RECOVERED STATE
```

With quantitative metrics at every stage.

---

# 59. Important Design Principle

The UI should **visualize the simulation**, not replace it.

Incorrect approach:

```text
User clicks "Failure"
        ↓
UI changes line color
        ↓
UI displays predefined "60% load"
```

Correct approach:

```text
User clicks "Failure"
        ↓
Backend modifies pandapower network
        ↓
Actual AC power flow is executed
        ↓
Actual results are extracted
        ↓
Backend sends results to UI
        ↓
UI visualizes actual results
```

The same principle applies to restoration.

Incorrect:

```text
Click Restore
     ↓
Animation shows recovery
```

Correct:

```text
Restore Component
       ↓
Modify pandapower network
       ↓
Run AC Power Flow
       ↓
Calculate new state
       ↓
Update dashboard
```

---

# 60. Complete End-to-End Algorithm

```text
START

↓
User selects IEEE network

↓
Load standard pandapower network

↓
Validate network

↓
Run healthy/base AC power flow

↓
Store baseline results

↓
User creates contingency

↓
Apply selected component outages

↓
Run post-contingency topology analysis

↓
Identify:
- connected components
- islands
- disconnected loads
- available sources

↓
Run post-contingency AC power flow

↓
If power flow fails:
    diagnose network condition
    identify infeasible/islanded regions
    calculate available metrics

↓
Calculate electrical impact

↓
Classify system state

↓
Identify failed/restorable components

↓
Generate candidate restoration actions

↓
FOR each candidate:

    Create temporary network copy

    Apply candidate restoration

    Run AC power flow

    Analyze topology

    Check:
    - convergence
    - voltage
    - line loading
    - transformer loading
    - generation
    - connectivity

    If infeasible:
        reject/penalize candidate

    Else:
        calculate restoration score

END FOR

↓
Rank feasible candidates

↓
Select best restoration action

↓
Apply selected action to current network

↓
Run AC power flow

↓
Record restoration state

↓
Check stopping condition

↓
If recovery target not achieved:

    Generate new candidates

    Evaluate again

    Select next action

    Repeat

↓
If recovery target achieved:

    Generate final restoration report

↓
Display:
- healthy state
- contingency state
- restoration sequence
- recovery metrics
- final state

↓
END
```

---

# 61. Final Project Architecture

The final software can be thought of as five major layers.

```text
┌─────────────────────────────────────────┐
│              PRESENTATION               │
│          Dashboard / Visualization      │
└────────────────────┬────────────────────┘
                     │
┌────────────────────▼────────────────────┐
│              CONTROL LAYER              │
│    User Actions / Simulation Control    │
└────────────────────┬────────────────────┘
                     │
┌────────────────────▼────────────────────┐
│          RESTORATION INTELLIGENCE       │
│ Candidate Generation / Scoring /        │
│ Restoration Sequence                    │
└────────────────────┬────────────────────┘
                     │
┌────────────────────▼────────────────────┐
│          ANALYSIS ENGINE                │
│ Power Flow / Impact / Topology          │
└────────────────────┬────────────────────┘
                     │
┌────────────────────▼────────────────────┐
│          POWER-SYSTEM MODEL             │
│       IEEE 57 + pandapower              │
└─────────────────────────────────────────┘
```

---

# 62. What Makes This a Complete Simulation

The system should not stop at:

> "I can turn a line off."

A complete simulation should demonstrate:

```text
Network Modeling
      +
Normal-State Analysis
      +
Contingency Creation
      +
Post-Contingency Simulation
      +
Topology Analysis
      +
Electrical Impact Assessment
      +
Restoration Candidate Generation
      +
Candidate Power-Flow Evaluation
      +
Restoration Optimization/Selection
      +
Sequential Restoration
      +
Recovery Measurement
      +
Visualization
      +
Algorithm Evaluation
```

---

# 63. Final Definition of the Simulation

The standalone simulation can be described as:

> **A Python-based power-system simulation and restoration platform that uses standard IEEE benchmark networks and pandapower to model normal operation, introduce electrical contingencies, evaluate their actual steady-state impact through AC power-flow analysis, and generate and simulate a prioritized sequence of restoration actions. Candidate restoration actions are evaluated using electrical feasibility and recovery metrics such as load restoration, bus energization, voltage performance, and component loading. The system provides an interactive visualization of the network's transition from a healthy state through contingency and restoration steps toward a recovered operating state.**

---

# 64. Development Priority

The development priority should be:

```text
Priority 1
──────────
IEEE 57 + pandapower
        ↓
Healthy AC Power Flow

Priority 2
──────────
Component Outages
        ↓
Actual Post-Contingency Simulation

Priority 3
──────────
Impact Assessment
        ↓
Electrical Metrics

Priority 4
──────────
Topology / Island Analysis

Priority 5
──────────
Basic Restoration

Priority 6
──────────
Automated Candidate Evaluation

Priority 7
──────────
Restoration Scoring

Priority 8
──────────
Sequential Restoration

Priority 9
──────────
Dashboard Integration

Priority 10
──────────
Baseline Comparison + Evaluation
```

---

# 65. Final Goal of the Module

At the end of development, a user should be able to open the application and perform the following workflow:

```text
1. Select IEEE 57-bus.

2. Load the network.

3. Run the healthy simulation.

4. View the healthy electrical state.

5. Select one or more components to fail.

6. Apply the contingency.

7. Run the post-contingency simulation.

8. View the actual electrical consequences.

9. Request a restoration plan.

10. The system evaluates possible restoration actions.

11. The system selects the best available action.

12. The user starts restoration replay.

13. The system restores components sequentially.

14. AC power flow is executed after every restoration step.

15. The dashboard updates the network and metrics.

16. The system stops when the recovery target is reached
    or no feasible restoration action remains.

17. The final restoration performance is displayed.

18. The result can be compared against baseline
    restoration strategies.
```

---

# 66. Core Principle of the Entire Project

The most important rule for implementation is:

> **Every electrical state shown by the system must be derived from the actual power-system model and simulation.**

The system should therefore follow:

```text
USER ACTION
    ↓
NETWORK MODEL CHANGE
    ↓
ACTUAL POWER-SYSTEM CALCULATION
    ↓
RESULT EXTRACTION
    ↓
ANALYSIS
    ↓
DECISION
    ↓
VISUALIZATION
```

and not:

```text
USER ACTION
    ↓
PREDEFINED VALUE
    ↓
ANIMATION
```

This distinction is critical because the objective is to build a genuine **power-system simulation and restoration decision-support system**, not merely a visual blackout simulator.
