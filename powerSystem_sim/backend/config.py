"""Central configuration for the simulation platform.

All thresholds and weights are documented here so the research choices are
transparent and tunable.
"""

from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
REPORTS_DIR = BACKEND_ROOT / "reports"
OUTPUTS_DIR = BACKEND_ROOT / "outputs"

# Voltage operating band (per unit).
# Note: pandapower's IEEE-57 case has a natively low-voltage region
# (~0.72 p.u. at buses 30-35). Voltage is therefore treated as a *soft*
# scoring penalty and a reported metric, NOT a hard feasibility gate.
VMIN_PU = 0.95
VMAX_PU = 1.05

# Thermal limit for lines/transformers (percent of rated loading).
MAX_LOADING_PCT = 100.0

# Thermal-rating normalization. The shipped IEEE-57 branch kA ratings are
# unrealistically high (~11-50 kA), making loading_percent ~1%. We rescale
# the branch ratings so the worst-loaded branch in the healthy base case
# sits at this percentage, using a single global rating per element type.
# This preserves the real, computed relative flow distribution while giving
# thermal overloads a meaningful margin for contingency study.
BASE_PEAK_LOADING_PCT = 80.0
NORMALIZE_THERMAL_RATINGS = True

# State classification thresholds (documented in simulation_plan.md section 20).
# Order matters: evaluated top to bottom.
CLASSIFICATION_RULES = [
    {"state": "NORMAL", "min_served_pct": 98.0, "require_converged": True,
     "max_violations": 0, "min_energized_bus_pct": 95.0},
    {"state": "DEGRADED", "min_served_pct": 75.0, "require_converged": True},
    {"state": "PARTIAL BLACKOUT", "min_served_pct": 25.0},
    {"state": "SEVERE FAILURE", "min_served_pct": -1.0},
]

# Restoration scoring weights (simulation_plan.md section 25), extended with
# relief terms so that reducing overloads/voltage stress is also rewarded.
W_LOAD = 1.0
W_BUS = 0.5
W_THERMAL = 2.0   # reward per overloaded element relieved
W_VOLTAGE = 0.5   # reward per voltage-violating bus relieved
W_OVERLOAD = 2.0  # penalty per new overloaded element introduced

# Restoration stopping conditions (section 29).
RESTORATION_TARGET_SERVED_PCT = 95.0
MAX_RESTORATION_STEPS = 100

# OPF verification: try AC OPF first, then DC OPF, otherwise mark unverified.
OPF_AC_FIRST = True
