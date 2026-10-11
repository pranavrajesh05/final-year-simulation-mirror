"""Translate auditable exposure evidence into benchmark-proxy ensembles."""

from __future__ import annotations

import hashlib
import json
import random
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from backend.integration.criticality import line_criticality, line_pair_candidates
from backend.networks.pglib import load_network
from backend.simulation.contingency import validate_scenario


REPO_ROOT = Path(__file__).resolve().parents[3]
INTEGRATION_DATA = REPO_ROOT / "power_mapping" / "integration_data"
EXPOSURE_FILE = INTEGRATION_DATA / "exposure_bundle.geojson"
PROFILES = ("conservative", "expected", "severe")
DEFAULT_SEED = 7
DEFAULT_ENSEMBLE_SIZE = 30


def load_exposure_bundle() -> dict:
    if not EXPOSURE_FILE.exists():
        raise FileNotFoundError(f"Exposure bundle not found: {EXPOSURE_FILE}")
    return json.loads(EXPOSURE_FILE.read_text())


def event_summary(bundle: dict | None = None) -> dict:
    bundle = bundle or load_exposure_bundle()
    eligible = [f for f in bundle["features"] if f["properties"].get("scenario_eligible")]
    return {
        **bundle.get("metadata", {}),
        "assets_total": len(bundle["features"]),
        "eligible_assets": len(eligible),
        "eligible_asset_ids": [f["properties"]["asset_id"] for f in eligible],
        "direct_transformer_count": sum(f["properties"].get("asset_role") == "power_transformer" for f in eligible),
    }


def _profile_contingencies(profile: str, proxy_ids: list[int], source_ids: list[str], common: dict) -> list[dict]:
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
    else:
        second.update({"status": "out"})
    return [first, second]


@lru_cache(maxsize=1)
def _mapping_basis() -> tuple[list[dict], list[dict]]:
    net = load_network()
    catalog = line_criticality(net)
    return catalog, line_pair_candidates(catalog)


def generate_mapping_batch(profile: str, ensemble_size: int = DEFAULT_ENSEMBLE_SIZE, seed: int = DEFAULT_SEED) -> dict:
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile!r}; expected one of {PROFILES}")
    if not 1 <= ensemble_size <= 120:
        raise ValueError("ensemble_size must be between 1 and 120")

    bundle = load_exposure_bundle()
    groups: dict[str, list[dict]] = defaultdict(list)
    for feature in bundle["features"]:
        props = feature["properties"]
        if props.get("scenario_eligible") and props.get("asset_role") == "transmission_line":
            groups[props.get("corridor_group_id") or props["asset_id"]].append(props)
    corridor = next((sorted(items, key=lambda item: item["asset_id"]) for items in groups.values() if len(items) >= 2), None)
    if corridor is None:
        raise ValueError("No eligible two-line exposed corridor exists in the exposure bundle")

    net = load_network()
    _, candidates = _mapping_basis()
    by_stratum = {name: [row for row in candidates if row["criticality_stratum"] == name]
                   for name in ("low", "medium", "high")}
    if any(not values for values in by_stratum.values()):
        raise RuntimeError("Unable to construct line-pair candidates in every criticality stratum")

    event_id = bundle["metadata"]["event_id"]
    fingerprint = hashlib.sha256(EXPOSURE_FILE.read_bytes()).hexdigest()
    batch_id = f"{event_id}_{profile}_N{ensemble_size}_S{seed}"
    rng = random.Random(seed)
    shuffled = {}
    for name, rows in by_stratum.items():
        shuffled[name] = list(rows)
        rng.shuffle(shuffled[name])

    source_ids = [item["asset_id"] for item in corridor[:2]]
    mappings = []
    strata = ("low", "medium", "high")
    counters = defaultdict(int)
    for index in range(ensemble_size):
        stratum = strata[index % len(strata)]
        pool = shuffled[stratum]
        candidate = pool[counters[stratum] % len(pool)]
        counters[stratum] += 1
        proxy_ids = list(candidate["line_ids"])
        common = {
            "source_event_id": event_id,
            "exposure_evidence": "EXACT_GEOMETRY",
            "damage_rule_id": f"PARALLEL_CORRIDOR_{profile.upper()}_V1",
            "mapping_batch_id": batch_id,
            "mapping_method": "balanced-criticality-strata/corridor-pair",
            "mapping_seed": seed,
            "proxy_criticality_stratum": stratum,
            "assumption_ids": [f"DAMAGE_PROFILE_{profile.upper()}", "IEEE57_BENCHMARK_PROXY"],
            "note": "IEEE-57 benchmark proxy; not a physical KSEB component identity",
        }
        contingencies = _profile_contingencies(profile, proxy_ids, source_ids, common)
        scenario = {
            "id": f"GEO_{profile[:4].upper()}_{index + 1:03d}",
            "name": f"Eloor {profile} proxy {index + 1}",
            "description": "Real Kerala flood exposure transferred to an IEEE-57 benchmark proxy.",
            "source": "flood_pipeline",
            "contingencies": contingencies,
        }
        errors = validate_scenario(net, scenario)
        if errors:
            raise RuntimeError("Generated invalid scenario: " + "; ".join(errors))
        mappings.append({
            "mapping_index": index + 1,
            "criticality_stratum": stratum,
            "pair_relation": candidate["relation"],
            "source_asset_ids": source_ids,
            "proxy_line_ids": proxy_ids,
            "proxy_descriptors": candidate["line_descriptors"],
            "scenario": scenario,
        })

    return {
        "batch_id": batch_id,
        "event_id": event_id,
        "profile": profile,
        "ensemble_size": ensemble_size,
        "seed": seed,
        "exposure_sha256": fingerprint,
        "claim": "Scenario transfer to IEEE-57; not a geographic or physical KSEB mapping.",
        "criticality_use": "Stratification only; flood exposure does not imply electrical criticality.",
        "mappings": mappings,
    }


def save_mapping_batch(batch: dict, directory: Path | None = None) -> Path:
    directory = directory or (INTEGRATION_DATA / "batches")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{batch['batch_id']}.json"
    path.write_text(json.dumps(batch, indent=2) + "\n")
    return path
