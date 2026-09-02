/**
 * Optional remote solver switch.
 * Default: in-app Newton–Raphson (validated vs pandapower).
 * Set VITE_POWERFLOW_URL to a FastAPI host to prefer the Python backend.
 */
import type { GridState, PowerCase, SolveResult } from "./types";
import { solvePowerFlow } from "./solver";

const REMOTE =
  typeof import.meta !== "undefined" ? import.meta.env["VITE_POWERFLOW_URL"] : undefined;

export function remoteSolverEnabled(): boolean {
  return Boolean(REMOTE && String(REMOTE).length > 0);
}

export async function solvePowerFlowMaybeRemote(
  pc: PowerCase,
  state: GridState,
  opts: { enforceQLimits?: boolean } = {},
): Promise<SolveResult> {
  if (!remoteSolverEnabled()) {
    return solvePowerFlow(pc, state, opts);
  }
  try {
    const res = await fetch(`${String(REMOTE).replace(/\/$/, "")}/solve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        case: pc.name,
        branchClosed: state.branchClosed,
        genOnline: state.genOnline,
        loadScale: state.loadScale,
        genP: state.genP,
        enforceQLimits: opts.enforceQLimits ?? true,
      }),
    });
    if (!res.ok) throw new Error(`Remote solver HTTP ${res.status}`);
    return (await res.json()) as SolveResult;
  } catch (err) {
    console.warn("Remote solver unavailable — falling back to in-app engine", err);
    return solvePowerFlow(pc, state, opts);
  }
}
