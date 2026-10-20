"""Data provenance manifest (written to data/SOURCES.json by scripts/fetch_data.py)."""

from __future__ import annotations

import hashlib
import json
import time

from backend import config

SOURCES = [
    {
        "id": "pglib_case57", "role": "Electrical network model (IEEE 57-bus)",
        "dataset": "IEEE PES Power Grid Library - Optimal Power Flow (PGLib-OPF) v23.07, pglib_opf_case57_ieee",
        "url": "https://raw.githubusercontent.com/power-grid-lib/pglib-opf/master/pglib_opf_case57_ieee.m",
        "license": "CC-BY 4.0", "citation": "S. Babaeinejadsarookolaee et al., arXiv:1908.02788 (2019); IEEE CDF, UW PSTCA",
        "local": "data/grid/pglib_opf_case57_ieee.m",
    },
    {
        "id": "pglib_baseline", "role": "Validation: published AC-OPF objective (PowerModels.jl)",
        "dataset": "PGLib-OPF BASELINE.md (Typical Operating Conditions)",
        "url": "https://raw.githubusercontent.com/power-grid-lib/pglib-opf/master/BASELINE.md",
        "license": "CC-BY 4.0", "citation": "PGLib-OPF", "local": "data/grid/PGLIB_BASELINE.md",
    },
    {
        "id": "rts_gmlc_branch", "role": "Repair durations for lines and transformers",
        "dataset": "RTS-GMLC SourceData/branch.csv (Duration, Perm OutRate, Tran OutRate)",
        "url": "https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/RTS_Data/SourceData/branch.csv",
        "license": "see GridMod/RTS-GMLC repository", "citation": "C. Barrows et al., IEEE Trans. Power Syst. 35(4), 2020; IEEE RTS-96",
        "local": "data/reliability/rts_gmlc_branch.csv",
    },
    {
        "id": "rts_gmlc_gen", "role": "Generator MTTR and hot-start times",
        "dataset": "RTS-GMLC SourceData/gen.csv (MTTR Hr, Start Time Hot Hr)",
        "url": "https://raw.githubusercontent.com/GridMod/RTS-GMLC/master/RTS_Data/SourceData/gen.csv",
        "license": "see GridMod/RTS-GMLC repository", "citation": "C. Barrows et al., IEEE Trans. Power Syst. 35(4), 2020",
        "local": "data/reliability/rts_gmlc_gen.csv",
    },
    {
        "id": "pfdelta_case57", "role": "Validation: solved N-1 / N-2 power-flow instances",
        "dataset": "PFΔ benchmark, case57 (n-1, n-2 raw PowerModels JSON)",
        "url": "https://huggingface.co/datasets/pfdelta/pfdelta/resolve/main/case57.tar.gz",
        "license": "CC-BY 4.0", "citation": "PFΔ: A Benchmark Dataset for Power Flow..., NeurIPS 2025 Datasets & Benchmarks, arXiv:2510.22048",
        "local": "data/external/pfdelta/case57 (sample extracted; archive not committed)",
    },
    {
        "id": "ieee_pes_tr135", "role": "Methodological basis",
        "dataset": "IEEE PES TR-135: AI for power system resilience (Sep 2025)",
        "url": None, "license": "IEEE", "citation": "IEEE PES PSOPE Task Force AISR, PES-TR135 (2025)",
        "local": "../Phase2/PES_TR_135_PSOPE_092525.pdf",
    },
]

ASSUMPTIONS = [
    {"parameter": "CASCADE_TRIP_PCT", "value": config.CASCADE_TRIP_PCT, "meaning": "branch protection trips above this loading"},
    {"parameter": "VOLL_PER_MWH", "value": config.VOLL_PER_MWH, "meaning": "shedding penalty in emergency OPF (only ordering matters)"},
    {"parameter": "REPAIR_CREWS", "value": config.REPAIR_CREWS, "meaning": "parallel repair crews"},
    {"parameter": "SWITCHING_TIME_H", "value": config.SWITCHING_TIME_H, "meaning": "time per switching operation"},
    {"parameter": "SUBSTATION_RESTORE_H", "value": config.SUBSTATION_RESTORE_H, "meaning": "flooded substation dewatering + inspection"},
    {"parameter": "SUBSTATION_RESTORE_KV_FRACTION", "value": config.SUBSTATION_RESTORE_KV_FRACTION,
     "meaning": "fraction of SUBSTATION_RESTORE_H by KSEB voltage class (smaller switchyard, fewer bays to test)"},
    {"parameter": "BLACK_START_FUELS", "value": sorted(config.BLACK_START_FUELS), "meaning": "gas units are black-start capable"},
    {"parameter": "LOAD_PRIORITY_WEIGHT", "value": config.LOAD_PRIORITY_WEIGHT,
     "meaning": "score weight per load priority class (3 = critical, 2 = important, 1 = normal); critical feeders are also restored first"},
    {"parameter": "COLD_LOAD_MULTIPLIER", "value": config.COLD_LOAD_MULTIPLIER,
     "meaning": "cold-load inrush of a de-energized feeder; pickup steps are sized and verified at this level"},
    {"parameter": "ISLAND_RESERVE_FRACTION", "value": config.ISLAND_RESERVE_FRACTION,
     "meaning": "share of online capacity kept as operating reserve when picking up load"},
    {"parameter": "KPI_TIME_POINTS_H", "value": config.KPI_TIME_POINTS_H,
     "meaning": "load-served checkpoints reported next to the final figure"},
    {"parameter": "CRANKING_CURTAIL_MAX_MW", "value": config.CRANKING_CURTAIL_MAX_MW, "meaning": "max temporary load curtailment to energize a cranking path"},
    {"parameter": "SCORE_WEIGHTS", "value": config.SCORE_WEIGHTS, "meaning": "hand-set baseline weights of S(a)"},
    {"parameter": "Kerala mapping", "value": "illustrative", "meaning": "IEEE-57 is a benchmark abstraction, not the KSEB network"},
    {"parameter": "KSEB feeder impedance", "value": "CEA Manual on Transmission Planning Criteria 2023",
     "meaning": "X_pu = x_pu_per_km[voltage class] * length_km, at 100 MVA base; the one physical "
                "quantity crossing from KSEB into proxy selection. Classes CEA does not tabulate "
                "(110, 33, 320 kV) are rescaled by (kV_published / kV_target)^2 and flagged cea_derived"},
    {"parameter": "double_circuit_split", "value": "line k -> two parallel circuits, each 2Z and B/2",
     "meaning": "equivalence-preserving augmentation so a KSEB parallel corridor maps onto a genuine "
                "parallel pair; pi-equivalent unchanged, verified by validation check V5 over all 65 lines"},
]


def sha256(path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def write_manifest() -> dict:
    items = []
    for s in SOURCES:
        local = config.ROOT / s["local"].split(" ")[0]
        items.append({**s, "sha256": sha256(local) if local.is_file() else None,
                      "present": local.exists()})
    manifest = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "sources": items, "assumptions": ASSUMPTIONS}
    (config.DATA_DIR / "SOURCES.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def read_manifest() -> dict:
    f = config.DATA_DIR / "SOURCES.json"
    return json.loads(f.read_text()) if f.exists() else write_manifest()
