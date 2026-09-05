# PFΔ (Power Flow Delta) Benchmark Dataset Sample

This folder contains a curated 30-sample subset of the **PFΔ** dataset for the IEEE 57-bus benchmark under N-1 (single-line outage) contingencies.

## Provenance

- **Dataset**: `pfdelta/pfdelta`
- **Citation / Publication**: MIT MOSSLab, NeurIPS 2025 Datasets & Benchmarks Track
- **URL**: [https://huggingface.co/datasets/pfdelta/pfdelta](https://huggingface.co/datasets/pfdelta/pfdelta)
- **Solver**: Computed using `PowerModels.jl` (AC power flow using nonlinear solver `Ipopt`) on IEEE 57-bus test case.

## Structure

```
pfdelta_data/
└── case57/
    └── n-1/
        └── raw/
            ├── sample_0.json
            ├── sample_124.json   # Outage: branch 8 (1-based) -> Line 7 (0-based)
            ├── sample_371.json   # Outage: branch 15 (1-based) -> Line 14 (0-based)
            ├── sample_413.json   # Outage: branch 1 (1-based) -> Line 0 (0-based)
            └── ... (30 files total, ~1.5 MB)
```

## Format Notes

- **Network Outage**: `data["network"]["branch"][branch_id]["br_status"]` (0 indicates the branch is outaged). Branch indices are 1-based (PowerModels.jl format).
- **Solved Voltages**: `data["solution"]["solution"]["bus"][bus_id]["vm"]` contains the solved AC voltage magnitude in per unit (p.u.).
