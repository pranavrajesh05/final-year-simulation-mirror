"""Electrical parameters for real KSEB feeders, derived from public CEA data.

The KSEB PSE GIS layer (pse.kseb.in v3.2) publishes geometry and voltage class
but no electrical parameters. CEA's "Manual on Transmission Planning Criteria
2023" publishes standard line constants per circuit per km, already expressed in
per unit on a 100 MVA base, which is the same base the IEEE-57 proxy uses. A
feeder's series reactance is therefore recoverable as:

    X_pu = X_pu_per_km[voltage class] * Length_km

SOURCE: CEA, Manual on Transmission Planning Criteria 2023, "Data for
Transmission Planning Studies - Line parameters (per unit / km / circuit, at
100 MVA base)".

Rows marked derived=True are not printed in that table. They are rescaled from
the nearest published conductor by the per-unit base ratio (kV_published /
kV_target)^2, which holds for the same conductor on a different base voltage.
Loads and generation dispatch remain unpublished, so these constants are not on
their own sufficient to solve a Kerala power flow.
"""

from __future__ import annotations

CEA_BASE_MVA = 100.0

# voltage_kv -> {r, x, b} in per unit per km per circuit at 100 MVA base
LINE_PARAMS: dict[int, dict] = {
    400: {"r": 1.800e-5, "x": 1.923e-4, "b": 6.02e-3,
          "conductor": "Twin ACSR Moose", "circuit": "D/C", "derived": False},
    220: {"r": 1.416e-4, "x": 8.227e-4, "b": 1.407e-3,
          "conductor": "ACSR Zebra", "circuit": "D/C", "derived": False},
    132: {"r": 7.823e-4, "x": 2.323e-3, "b": 4.950e-4,
          "conductor": "ACSR Panther", "circuit": "D/C", "derived": False},
    66:  {"r": 6.299e-3, "x": 1.024e-2, "b": 1.242e-4,
          "conductor": "ACSR Dog", "circuit": "D/C", "derived": False},
}

# Classes KSEB operates that CEA does not tabulate, rescaled by (kV_pub/kV)^2.
for _kv, _from in ((110, 132), (33, 66)):
    _src = LINE_PARAMS[_from]
    _k = (_from / _kv) ** 2
    LINE_PARAMS[_kv] = {
        "r": _src["r"] * _k, "x": _src["x"] * _k, "b": _src["b"] / _k,
        "conductor": _src["conductor"], "circuit": _src["circuit"],
        "derived": True, "derived_from_kv": _from,
    }
# 320 kV HVDC terminals are not AC lines; treat as 400 kV AC for geometry only.
LINE_PARAMS[320] = {**LINE_PARAMS[400], "derived": True, "derived_from_kv": 400}


def _class_for(voltage_kv: float | None) -> int | None:
    if voltage_kv is None:
        return None
    kv = int(round(float(voltage_kv)))
    return kv if kv in LINE_PARAMS else min(LINE_PARAMS, key=lambda k: abs(k - kv))


def feeder_impedance(voltage_kv: float | None, length_km: float | None) -> dict | None:
    """Per-unit series impedance of one circuit of a KSEB feeder (100 MVA base)."""
    kv = _class_for(voltage_kv)
    if kv is None or not length_km:
        return None
    p = LINE_PARAMS[kv]
    length = float(length_km)
    return {
        "voltage_kv": kv,
        "length_km": round(length, 3),
        "r_pu": p["r"] * length,
        "x_pu": p["x"] * length,
        "b_pu": p["b"] * length,
        "conductor": p["conductor"],
        "circuit": p["circuit"],
        "cea_derived": p["derived"],
        "source": "CEA Manual on Transmission Planning Criteria 2023",
    }


def corridor_target_x_pu(feeders: list[dict]) -> float | None:
    """Mean per-circuit reactance of a flood-exposed corridor, in per unit.

    `feeders` are KSEB feeder metadata dicts carrying voltage_kv and length_km.
    Returns None when neither is available, in which case callers must not claim
    an impedance-matched selection.
    """
    xs = []
    for f in feeders:
        z = feeder_impedance(f.get("voltage_kv"), f.get("length_km"))
        if z:
            xs.append(z["x_pu"])
    return sum(xs) / len(xs) if xs else None
