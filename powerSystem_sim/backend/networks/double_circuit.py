"""Equivalence-preserving double-circuit augmentation of the IEEE-57 proxy.

The real KSEB failure mode is a *parallel double circuit*: two circuits on one
right-of-way, both taken out by the same flood. IEEE-57 as published contains
exactly one parallel line pair (L31+L32) and it sits at X = 1.206 pu, far from
any Kerala corridor, so selecting among existing pairs cannot satisfy pair
topology and reactance magnitude at the same time.

Splitting a single line into two parallel circuits resolves this. For a branch
of series impedance Z and total shunt susceptance B, two parallel circuits each
carrying 2Z and B/2 have the identical pi-equivalent:

    (2Z . 2Z) / (2Z + 2Z) = Z        and        B/2 + B/2 = B

The base-case power flow is therefore unchanged - bus voltages, angles and all
other branch flows are bit-for-bit identical - while the corridor is now a
genuine parallel double circuit whose *per-circuit* reactance is 2X. Choosing
the line that minimises |2X - X_corridor| matches the real feeder's per-circuit
reactance and its topology simultaneously.

Thermal rating is split in half per circuit so total corridor capacity is also
preserved; each circuit keeps the full repair MTTR, since a flood takes both.

This is an augmentation of the published benchmark, not a re-parameterisation of
it: the electrical behaviour of the network is provably unchanged (see the
validation suite, which re-runs V1/V2 against the augmented case).
"""

from __future__ import annotations

import pandapower as pp


def line_x_pu(net, idx: int) -> float:
    """Series reactance of a line in per unit on the network's own MVA base."""
    row = net.line.loc[idx]
    x_ohm = float(row.x_ohm_per_km) * float(row.length_km)
    vn_kv = float(net.bus.at[int(row.from_bus), "vn_kv"])
    z_base = (vn_kv ** 2) / float(net.sn_mva)
    return x_ohm / z_base if z_base else 0.0


def best_split_line(net, target_x_pu: float) -> dict | None:
    """Line whose split halves best match a KSEB corridor's per-circuit reactance.

    Splitting line k yields two parallel circuits of per-circuit reactance 2*X_k,
    so the candidate is scored on |2*X_k - target|.
    """
    if target_x_pu is None:
        return None
    best = None
    for idx in net.line.index:
        per_circuit = 2.0 * line_x_pu(net, int(idx))
        err = abs(per_circuit - target_x_pu)
        if best is None or err < best["x_pu_abs_error"]:
            best = {
                "split_line_id": int(idx),
                "per_circuit_x_pu": round(per_circuit, 8),
                "x_pu_abs_error": round(err, 8),
            }
    return best


def split_line(net, line_id: int) -> list[int]:
    """Replace one line with two parallel circuits, preserving the pi-equivalent.

    Returns the two circuit line ids. The first reuses the original index so
    existing references stay valid; the second is appended.
    """
    line_id = int(line_id)
    if line_id not in net.line.index:
        raise KeyError(f"line {line_id} not in network")

    row = net.line.loc[line_id].copy()

    # Each circuit carries double the series impedance, half the shunt charging
    # and half the thermal rating, so the pair is equivalent to the original.
    halved = {
        "r_ohm_per_km": float(row.r_ohm_per_km) * 2.0,
        "x_ohm_per_km": float(row.x_ohm_per_km) * 2.0,
        "c_nf_per_km": float(row.c_nf_per_km) / 2.0,
        "g_us_per_km": float(row.g_us_per_km) / 2.0,
        "max_i_ka": float(row.max_i_ka) / 2.0,
    }
    for col, val in halved.items():
        net.line.at[line_id, col] = val
    for col in ("rate_mva", "max_i_ka_nominal"):
        if col in net.line.columns:
            net.line.at[line_id, col] = float(row[col]) / 2.0
    net.line.at[line_id, "name"] = f"{row['name']}_C1"

    circuit_2 = pp.create_line_from_parameters(
        net,
        from_bus=int(row.from_bus),
        to_bus=int(row.to_bus),
        length_km=float(row.length_km),
        r_ohm_per_km=halved["r_ohm_per_km"],
        x_ohm_per_km=halved["x_ohm_per_km"],
        c_nf_per_km=halved["c_nf_per_km"],
        g_us_per_km=halved["g_us_per_km"],
        max_i_ka=halved["max_i_ka"],
        name=f"{row['name']}_C2",
        in_service=bool(row.in_service),
        type=row.type,
        parallel=1,
        df=float(row.df),
    )
    for col, val in (
        ("max_loading_percent", row.get("max_loading_percent")),
        ("rate_mva", float(row["rate_mva"]) / 2.0 if "rate_mva" in net.line.columns else None),
        ("max_i_ka_nominal", halved["max_i_ka"]),
        ("repair_h", row.get("repair_h")),
    ):
        if col in net.line.columns and val is not None:
            net.line.at[circuit_2, col] = val

    return [line_id, int(circuit_2)]
