"""Central configuration.

Every parameter carries its provenance: SOURCE (a dataset/standard in
data/SOURCES.json) or ASSUMPTION (a documented modelling choice that is
reported alongside results).
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SCENARIO_DIR = ROOT / "scenarios"
OUTPUT_DIR = ROOT / "outputs"
MODEL_DIR = DATA_DIR / "models"
VALIDATION_DIR = DATA_DIR / "validation"

# SOURCE: PGLib-OPF v23.07, IEEE 57-bus (CC-BY 4.0).
PGLIB_CASE = DATA_DIR / "grid" / "pglib_opf_case57_ieee.m"
PGLIB_BASELINE = DATA_DIR / "grid" / "PGLIB_BASELINE.md"
PGLIB_CASE_NAME = "pglib_opf_case57_ieee"

# SOURCE: RTS-GMLC (IEEE RTS-96 based) reliability tables.
RTS_BRANCH_CSV = DATA_DIR / "reliability" / "rts_gmlc_branch.csv"
RTS_GEN_CSV = DATA_DIR / "reliability" / "rts_gmlc_gen.csv"

F_HZ = 50.0  # ASSUMPTION: Indian grid frequency; per-unit results are frequency independent.

# --- Verification gate (architecture block 9) ---------------------------------
# SOURCE: per-bus equipment limits from the PGLib case (0.94-1.06 p.u.).
USE_CASE_VOLTAGE_LIMITS = True
# Architecture block 9 / dashboard KPI band. Reported as "voltage violations".
REPORT_VMIN_PU = 0.95
REPORT_VMAX_PU = 1.05
THERMAL_LIMIT_PCT = 100.0          # SOURCE: PGLib rate_a
GEN_P_TOL_MW = 1.0                 # numerical tolerance on generator limits
GEN_Q_TOL_MVAR = 1.0
VOLTAGE_TOL_PU = 1e-3
SERVED_TOL_MW = 0.5

# --- Damage simulation (architecture block 5) ----------------------------------
# ASSUMPTION: branch protection trips sustained overloads above this loading
# before operators can intervene (quasi-steady-state cascade model).
CASCADE_TRIP_PCT = 120.0
CASCADE_MAX_ROUNDS = 20
# ASSUMPTION: value of lost load used only to make shedding the last resort in
# the emergency OPF (gen marginal costs in PGLib are 17-37 $/MWh).
VOLL_PER_MWH = 5000.0

# --- Restoration model (architecture blocks 6-10) ------------------------------
REPAIR_CREWS = 3                   # ASSUMPTION
SWITCHING_TIME_H = 0.25            # ASSUMPTION: time per switching operation
SUBSTATION_RESTORE_H = 72.0        # ASSUMPTION: dewatering + inspection of a flooded substation
# ASSUMPTION: same work scaled by voltage class for real KSEB substations, where
# the switchyard size and bay count (hence bays to dry and insulation-test) fall
# with voltage. Fractions of SUBSTATION_RESTORE_H; the highest class is the base.
SUBSTATION_RESTORE_KV_FRACTION = {220: 1.0, 110: 0.5, 66: 0.333, 33: 0.167}
# ASSUMPTION: generator fuel -> RTS-GMLC unit type used for MTTR/start times,
# and black-start capability (gas turbines are the usual black-start units).
FUEL_TO_RTS_UNIT = {"COW": "STEAM", "NG": "CT", "SYNC": "SYNC_COND"}
BLACK_START_FUELS = {"NG"}
MAX_RESTORATION_STEPS = 120
RADIALITY_REQUIRED = False         # transmission networks are meshed

# --- Practical restoration model ----------------------------------------------
# ASSUMPTION: load priority classes supplied by the damage assessment
# (3 = critical feeders: hospitals, water, telecom; 2 = important; 1 = normal).
# The score's load term and the reported KPIs are weighted by these.
LOAD_PRIORITY_WEIGHT = {3: 3.0, 2: 1.5, 1: 1.0}
CRITICAL_PRIORITY = 3
# ASSUMPTION: cold-load pickup. A feeder that has been de-energized draws more
# than its nominal demand when restored (loss of diversity, motor and thermostat
# restart). Pickup steps are sized so the *cold* demand fits the island's
# headroom, and the physics gate is evaluated at the cold demand level.
COLD_LOAD_MULTIPLIER = 1.5
MIN_PICKUP_FRACTION = 0.1          # ignore pickup steps smaller than this share of a load
ISLAND_RESERVE_FRACTION = 0.05     # ASSUMPTION: keep 5% of online capacity as operating reserve
# Load-served checkpoints reported alongside the final figure.
KPI_TIME_POINTS_H = [6, 24, 72]

# Score S(a) = w1*L + w2*B + w3*T + w4*V - w5*O   (architecture block 8)
#   L: priority-weighted served-load recovery / total priority-weighted load
#   B: newly energized buses / total buses
#   T: overloaded branches relieved / max(1, overloaded before)
#   V: voltage-band violations removed / total buses
#   O: new overloaded branches (count)
# ASSUMPTION: hand-set baseline weights (sensitivity: +/-50% changes ENS by <0.1%).
SCORE_WEIGHTS = {"w1": 1.0, "w2": 0.3, "w3": 0.2, "w4": 0.1, "w5": 0.5}

TOP_K = 5
REDISPATCH_ON_GATE_FAIL = True     # corrective OPF redispatch before rejecting
# ASSUMPTION: to energize a cranking path (substation, unit, branch) when all units are at
# their limits, operators may briefly curtail up to this much load (AC-verified, reported).
CRANKING_CURTAIL_MAX_MW = 20.0
RANDOM_SEED = 7

POLICIES = ["hybrid_ml", "ac_only", "priority_pjm"]

# State classification (served %, violations)
CLASSIFICATION_RULES = [
    ("NORMAL", 99.9, True),
    ("DEGRADED", 90.0, False),
    ("PARTIAL BLACKOUT", 25.0, False),
    ("SEVERE BLACKOUT", -1.0, False),
]
