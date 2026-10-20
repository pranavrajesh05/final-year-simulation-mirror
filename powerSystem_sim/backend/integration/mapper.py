"""Translate auditable exposure evidence into benchmark-proxy ensembles."""

from __future__ import annotations

import hashlib
import json
import random
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from backend.integration.criticality import (
    line_criticality,
    line_pair_candidates,
    line_split_candidates,
)
from backend.networks.pglib import load_network
from backend.simulation.contingency import validate_scenario
from backend.integration.kseb_electrical import corridor_target_x_pu, feeder_impedance


REPO_ROOT = Path(__file__).resolve().parents[3]
INTEGRATION_DATA = REPO_ROOT / "power_mapping" / "integration_data"
GLOBAL_EXPOSURE_FILE = INTEGRATION_DATA / "exposure_bundle.geojson"
PROFILES = ("conservative", "expected", "severe")
DEFAULT_SEED = 7
DEFAULT_ENSEMBLE_SIZE = 30


def _event_bundle_path(event_id: str) -> Path:
    return INTEGRATION_DATA / "events" / event_id / "exposure_bundle.geojson"


def load_exposure_bundle(event_id: str | None = None) -> dict:
    """Load the exposure bundle for an event, or the global Eloor bundle as fallback."""
    if event_id:
        path = _event_bundle_path(event_id)
        if path.exists():
            return json.loads(path.read_text())
        # Fall through to global if per-event bundle missing
    if GLOBAL_EXPOSURE_FILE.exists():
        return json.loads(GLOBAL_EXPOSURE_FILE.read_text())
    raise FileNotFoundError("No exposure bundle found. Run extract_aoi_assets.py for this event.")


def event_summary(event_id: str | None = None) -> dict:
    bundle = load_exposure_bundle(event_id)
    eligible = [f for f in bundle["features"] if f["properties"].get("scenario_eligible")]
    meta = bundle.get("metadata", {})
    return {
        **meta,
        "assets_total": len(bundle["features"]),
        "eligible_assets": len(eligible),
        "eligible_asset_ids": [f["properties"]["asset_id"] for f in eligible],
        "direct_transformer_count": sum(
            f["properties"].get("asset_role") == "power_transformer" for f in eligible
        ),
    }


def _profile_contingencies(
    profile: str,
    proxy_ids: list[int],
    source_ids: list[str],
    common: dict,
    variant: str = "A",
) -> list[dict]:
    """Build contingency list for a profile.

    For the Expected profile, variant="A" assigns the stronger failure (out) to
    the first source/proxy pair and variant="B" swaps the assignment, giving a
    mirrored ensemble that covers both possible orderings.
    """
    if profile == "expected" and variant == "B":
        # Swap: first corridor is derated, second is out
        first = {
            "component_type": "line", "id": proxy_ids[0],
            "status": "derated", "derate_pct": 30.0, "risk": "high",
            "source_asset_ids": [source_ids[0]], **common,
        }
        second = {
            "component_type": "line", "id": proxy_ids[1],
            "status": "out", "risk": "high",
            "source_asset_ids": [source_ids[1]], **common,
        }
        return [first, second]

    first = {
        "component_type": "line", "id": proxy_ids[0], "status": "out", "risk": "high",
        "source_asset_ids": [source_ids[0]], **common,
    }
    if profile == "conservative":
        return [first]

    second = {
        "component_type": "line", "id": proxy_ids[1], "risk": "high",
        "source_asset_ids": [source_ids[1]], **common,
    }
    if profile == "expected":
        second.update({"status": "derated", "derate_pct": 30.0})
    else:  # severe
        second.update({"status": "out"})
    return [first, second]


@lru_cache(maxsize=1)
def _mapping_basis() -> tuple[list[dict], list[dict], list[dict]]:
    net = load_network()
    catalog = line_criticality(net)
    return catalog, line_pair_candidates(catalog), line_split_candidates(catalog, len(net.line))


def generate_mapping_batch(
    profile: str,
    ensemble_size: int = DEFAULT_ENSEMBLE_SIZE,
    seed: int = DEFAULT_SEED,
    event_id: str | None = None,
    corridor_id: str | None = None,
) -> dict:
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile!r}; expected one of {PROFILES}")
    if not 1 <= ensemble_size <= 120:
        raise ValueError("ensemble_size must be between 1 and 120")

    bundle = load_exposure_bundle(event_id)
    groups: dict[str, list[dict]] = defaultdict(list)
    for feature in bundle["features"]:
        props = feature["properties"]
        if props.get("scenario_eligible") and props.get("asset_role") == "transmission_line":
            groups[props.get("corridor_group_id") or props["asset_id"]].append(props)

    eligible = {gid: items for gid, items in groups.items() if len(items) >= 2}
    if not eligible:
        raise ValueError("No eligible two-line exposed corridor exists in the exposure bundle")

    if corridor_id and corridor_id in eligible:
        corridor = sorted(eligible[corridor_id], key=lambda item: item["asset_id"])
    else:
        # Default: pick highest-voltage corridor (most critical)
        def _voltage(items: list[dict]) -> float:
            try:
                return float(items[0].get("voltage_kv") or 0)
            except (TypeError, ValueError):
                return 0.0
        best_gid = max(eligible, key=lambda gid: _voltage(eligible[gid]))
        corridor = sorted(eligible[best_gid], key=lambda item: item["asset_id"])
        corridor_id = best_gid

    net = load_network()

    resolved_event_id = bundle["metadata"]["event_id"]
    bundle_path = _event_bundle_path(resolved_event_id)
    if not bundle_path.exists():
        bundle_path = GLOBAL_EXPOSURE_FILE
    fingerprint = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
    corridor_slug = (corridor_id or "").replace(" ", "_")[:24]
    batch_id = f"{resolved_event_id}_{profile}_N{ensemble_size}_S{seed}_{corridor_slug}" if corridor_slug else f"{resolved_event_id}_{profile}_N{ensemble_size}_S{seed}"

    # Detect if this is a KSEB real-topology bundle — enriches note/claim fields
    is_kseb = bundle.get("metadata", {}).get("source", "").startswith("kseb_pse")
    kseb_corridor_names: dict[str, str] = {}
    if is_kseb:
        for feat in bundle["features"]:
            p = feat["properties"]
            if p.get("corridor_group_id") and p.get("asset_id") in [item["asset_id"] for item in corridor[:2]]:
                kseb_corridor_names[p["asset_id"]] = (
                    f"{p.get('name', p['asset_id'])} ({p.get('voltage_kv', '?')} kV)"
                )

    source_ids = [item["asset_id"] for item in corridor[:2]]

    # Electrical target: per-circuit series reactance of the real KSEB corridor,
    # from CEA standard line constants x the feeder's own length. This is the one
    # physical quantity that crosses from the KSEB layer into proxy selection.
    corridor_props = [
        next((f["properties"] for f in bundle["features"]
              if f["properties"].get("asset_id") == sid), {})
        for sid in source_ids
    ]
    target_x_pu = corridor_target_x_pu(corridor_props)

    # Candidate family. With a KSEB reactance target, each candidate is a line
    # to split into two parallel circuits (networks/double_circuit.py): the
    # pi-equivalent is unchanged, so the base case is identical, but the proxy
    # becomes a genuine parallel double circuit - the real failure mode - whose
    # per-circuit reactance is 2*X_k and can be matched to the corridor.
    # Without a target there is nothing to match, so fall back to the published
    # network's own line pairs, which are almost all series-adjacent.
    _, pair_candidates, split_candidates = _mapping_basis()
    use_split = target_x_pu is not None
    candidates = split_candidates if use_split else pair_candidates
    by_stratum = {
        name: [row for row in candidates if row["criticality_stratum"] == name]
        for name in ("low", "medium", "high")
    }
    if any(not values for values in by_stratum.values()):
        raise RuntimeError("Unable to construct line candidates in every criticality stratum")

    rng = random.Random(seed)
    shuffled: dict[str, list[dict]] = {}
    for name, rows in by_stratum.items():
        pool = list(rows)
        rng.shuffle(pool)
        if target_x_pu is not None:
            # Nearest per-circuit reactance first; the seeded shuffle only
            # breaks ties. Every split candidate is already a parallel pair, so
            # topology and magnitude are satisfied together.
            pool.sort(key=lambda c: abs(c.get("mean_x_pu", 0.0) - target_x_pu))
        shuffled[name] = pool
    mappings = []
    strata = ("low", "medium", "high")
    counters: dict[str, int] = defaultdict(int)

    # For Expected profile: first half = variant A, second half = variant B (mirrored)
    half = ensemble_size // 2

    for index in range(ensemble_size):
        stratum = strata[index % len(strata)]
        pool = shuffled[stratum]
        candidate = pool[counters[stratum] % len(pool)]
        counters[stratum] += 1
        proxy_ids = list(candidate["line_ids"])
        split_line_id = candidate.get("split_line_id")
        # Validate against the network the simulator will actually build.
        scenario_net = load_network(split_line=split_line_id) if split_line_id is not None else net

        # Mirrored assignment: variant B swaps the out/derated assignment
        assignment_variant = "A"
        if profile == "expected":
            assignment_variant = "A" if index < half else "B"

        if is_kseb:
            kseb_label = " & ".join(kseb_corridor_names.values()) or "KSEB corridor"
            note = (
                f"Real KSEB corridor: {kseb_label}. "
                "IEEE-57 used as power-flow proxy; restoration priority reflects real feeder hierarchy."
            )
            assumption_ids = [f"DAMAGE_PROFILE_{profile.upper()}", "IEEE57_BENCHMARK_PROXY", "KSEB_REAL_TOPOLOGY"]
        else:
            note = "IEEE-57 benchmark proxy; not a physical KSEB component identity"
            assumption_ids = [f"DAMAGE_PROFILE_{profile.upper()}", "IEEE57_BENCHMARK_PROXY"]

        common = {
            "source_event_id": resolved_event_id,
            "exposure_evidence": "EXACT_GEOMETRY",
            "damage_rule_id": f"PARALLEL_CORRIDOR_{profile.upper()}_V1",
            "mapping_batch_id": batch_id,
            "mapping_method": ("balanced-criticality-strata/double-circuit-split"
                               if use_split else "balanced-criticality-strata/corridor-pair"),
            "mapping_seed": seed,
            "proxy_criticality_stratum": stratum,
            "assumption_ids": assumption_ids,
            "note": note,
        }
        if profile == "expected":
            common["assignment_variant"] = assignment_variant

        contingencies = _profile_contingencies(profile, proxy_ids, source_ids, common, assignment_variant)
        scenario = {
            "id": f"GEO_{profile[:4].upper()}_{index + 1:03d}",
            "name": f"{resolved_event_id} {profile} proxy {index + 1}",
            "description": "Real flood exposure transferred to an IEEE-57 benchmark proxy.",
            "source": "flood_pipeline",
            "contingencies": contingencies,
        }
        if split_line_id is not None:
            # The simulator rebuilds this augmentation before applying damage.
            scenario["network_augmentation"] = {
                "type": "double_circuit_split",
                "split_line": split_line_id,
                "circuits": proxy_ids,
            }
        errors = validate_scenario(scenario_net, scenario)
        if errors:
            raise RuntimeError("Generated invalid scenario: " + "; ".join(errors))
        mappings.append({
            "mapping_index": index + 1,
            "criticality_stratum": stratum,
            "pair_relation": candidate["relation"],
            "split_line_id": split_line_id,
            "proxy_mean_x_pu": candidate.get("mean_x_pu"),
            "x_pu_abs_error": (round(abs(candidate.get("mean_x_pu", 0.0) - target_x_pu), 8)
                               if target_x_pu is not None else None),
            "source_asset_ids": source_ids,
            "proxy_line_ids": proxy_ids,
            "proxy_descriptors": candidate["line_descriptors"],
            "assignment_variant": assignment_variant if profile == "expected" else None,
            "scenario": scenario,
        })

    result: dict = {
        "batch_id": batch_id,
        "event_id": resolved_event_id,
        "profile": profile,
        "ensemble_size": ensemble_size,
        "seed": seed,
        "exposure_sha256": fingerprint,
        "topology_source": "kseb_pse_v3.2" if is_kseb else "osm_overpass",
        "mirrored_assignment": profile == "expected",
        "mirrored_assignment_note": (
            "Expected profile: variants A (first=out,second=derated) and B (first=derated,second=out) "
            "are both represented. Report ensemble percentiles; do not single out one variant."
        ) if profile == "expected" else None,
        "claim": (
            "Scenario anchored on real KSEB feeder topology (pse.kseb.in v3.2). "
            "IEEE-57 used as power-flow proxy; restoration ordering reflects actual feeder hierarchy."
        ) if is_kseb else "Scenario transfer to IEEE-57; not a geographic or physical KSEB mapping.",
        "criticality_use": "Stratification only; flood exposure does not imply electrical criticality.",
        "mappings": mappings,
    }
    if is_kseb:
        # Audit trail for how the proxy pairs were chosen.
        result["proxy_selection"] = {
            "criterion": ("nearest per-circuit series reactance to the KSEB corridor, "
                          "within balanced criticality strata; each candidate is an "
                          "equivalence-preserving double-circuit split, so the proxy is "
                          "a genuine parallel pair")
            if use_split else "balanced criticality strata only",
            "candidate_family": "double_circuit_split" if use_split else "published_line_pairs",
            "augmentation": ({
                "type": "double_circuit_split",
                "rule": "line k -> two parallel circuits, each 2Z and B/2",
                "equivalence": "pi-equivalent unchanged; base-case power flow identical",
                "per_circuit_x_pu": "2 * X_k",
            } if use_split else None),
            "target_x_pu": round(target_x_pu, 6) if target_x_pu is not None else None,
            "impedance_source": "CEA Manual on Transmission Planning Criteria 2023",
            "feeder_impedances": [
                {"asset_id": sid, **(feeder_impedance(cp.get("voltage_kv"), cp.get("length_km")) or {})}
                for sid, cp in zip(source_ids, corridor_props)
            ],
        }
        # Surface the real KSEB feeder names prominently for the UI
        result["kseb_exposed_corridor"] = {
            aid: name for aid, name in kseb_corridor_names.items()
        }
        result["kseb_source_feeders"] = [
            next(
                (f["properties"] for f in bundle["features"]
                 if f["properties"].get("asset_id") == sid),
                {"asset_id": sid},
            )
            for sid in source_ids
        ]
        # Collect flood-exposed substations for the restoration plan and UI
        substation_roles = {"substation", "generating_station", "power_transformer"}
        flood_substations = []
        for feat in bundle["features"]:
            p = feat["properties"]
            role = p.get("asset_role", "")
            if p.get("flood_exposed") and role in substation_roles:
                flood_substations.append({
                    "asset_id": p.get("asset_id", ""),
                    "name": p.get("name", p.get("asset_id", "")),
                    "asset_role": role,
                    "voltage_kv": p.get("voltage_kv"),
                    "feeder_code": p.get("feeder_code"),
                })
        result["flood_exposed_substations"] = flood_substations
    return result


def save_mapping_batch(batch: dict, directory: Path | None = None) -> Path:
    directory = directory or (INTEGRATION_DATA / "batches")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{batch['batch_id']}.json"
    path.write_text(json.dumps(batch, indent=2) + "\n")
    return path
