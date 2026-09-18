# AI-guided post-flood power grid restoration

Architecture: `Phase2/archi.jpeg` · project context: `Phase2/complete_project_context_and_roadmap.md`.

## Electrical simulation & restoration (Phase 2): `powerSystem_sim/`

Flood contingency list → damaged IEEE 57-bus grid (PGLib-OPF) → candidate actions →
XGBoost surrogate ranking → AC power-flow verification → sequential restoration plan.
Validated against PYPOWER, the published PGLib-OPF baseline and PFΔ (NeurIPS 2025).
See `powerSystem_sim/README.md` for data sources, pipeline and commands.

Quick start:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python powerSystem_sim/scripts/run_demo.py        # precompute S1-S6 + outputs/index.html
.venv/bin/python -m uvicorn backend.api.routes:app --app-dir powerSystem_sim --port 8000
cd grid-restoration-ui && npm install && npm run dev          # dashboard at http://localhost:5173
```

## Earlier prototypes (kept for reference)

- `ieee57_disaster_restoration.py`, `maria_data_driven_restoration.py`: first IEEE-57 demo driven by
  Hurricane Maria recovery data (Román et al., 2019). Superseded by `powerSystem_sim/`; they use
  pandapower's bundled `case57`, whose conversion gives incorrect voltages.
- `download_nasa_black_marble.py`, `NASA_TOKEN_SETUP.md`: NASA Black Marble nighttime-lights download.
