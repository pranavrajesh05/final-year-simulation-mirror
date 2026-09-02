# Grid Restoration Simulator

AC power-flow validated black-start restoration on **IEEE 14 / 30 / 57 / 118** bus systems. Induce line / transformer / generator / busbar / storm / blackout contingencies, then auto-plan or manually switch — every candidate action is checked with a full Newton–Raphson solve.

Built against the IEEE 57 reference (80 branches, 17 transformers, 7 units) and the restoration workflow in `things-to-do.md` / `ieee57-description.md`.

## Run locally

```sh
npm i
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`). Default case is IEEE 57.

### Typical demo flow

1. Pick a case (IEEE 57 is the mentor-facing benchmark).
2. **Apply fault** → Total blackout or N-k storm.
3. **Auto-plan restoration** → scrub / play the timeline; watch served-load and voltage charts.
4. Optional: **Manual switch** — click open branches / units; invalid AC states are rejected.

The in-app TypeScript solver is the default (regression-checked vs pandapower `runpp`, ~1e-9 pu). Optional Python service: see `backend/README.md` and set `VITE_POWERFLOW_URL`.

This project was built with [Lovable](https://lovable.dev).
