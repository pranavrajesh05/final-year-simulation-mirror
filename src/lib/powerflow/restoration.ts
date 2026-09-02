import { cloneState } from "./faults";
import { findIslands, solvePowerFlow } from "./solver";
import type { GridState, PowerCase, SolveResult } from "./types";

export type ActionKind =
  | "start_gen"
  | "close_branch"
  | "pickup_load"
  | "shed_load"
  | "observe";

export interface RestorationAction {
  kind: ActionKind;
  target: number;
  amount?: number;
  label: string;
  detail: string;
  durationMin: number;
}

export interface RestorationStep {
  index: number;
  timeMin: number;
  action: RestorationAction;
  state: GridState;
  result: SolveResult;
  servedPct: number;
  energizedPct: number;
  accepted: boolean;
}

export interface PlanOptions {
  blackStart: number[];
  /** max single load pickup as % of online capacity (cold-load pickup limit) */
  maxPickupPct: number;
  /** spinning reserve kept, % of online capacity */
  reservePct: number;
  enforceQLimits: boolean;
}

export const DEFAULT_PLAN_OPTIONS: PlanOptions = {
  blackStart: [],
  maxPickupPct: 8,
  reservePct: 5,
  enforceQLimits: true,
};

const DUR = {
  blackStartGen: 20,
  gen: 12,
  branch: 3,
  pickup: 5,
};

/** Target (pre-fault) demand scaling per bus. */
function targetScale(pc: PowerCase): number[] {
  return pc.bus.map(() => 1);
}

export function prepareRestorationStart(pc: PowerCase, faulted: GridState): GridState {
  const s = cloneState(faulted);
  const pre = solvePowerFlow(pc, s, {});
  // de-energized buses drop their load; it will be picked back up step by step
  pc.bus.forEach((_, i) => {
    if (!pre.energized[i]) s.loadScale[i] = 0;
  });
  return s;
}

function onlineCapacity(pc: PowerCase, s: GridState, energized: boolean[]): number {
  return pc.gen.reduce(
    (acc, g, i) => acc + (s.genOnline[i] && energized[g.bus] ? g.Pmax : 0),
    0,
  );
}

function redispatch(pc: PowerCase, s: GridState, energized: boolean[]) {
  const comp = findIslands(pc, s);
  const byIsland = new Map<number, number[]>();
  comp.forEach((c, bus) => {
    const arr = byIsland.get(c) ?? [];
    arr.push(bus);
    byIsland.set(c, arr);
  });
  for (const [, buses] of byIsland) {
    const load = buses.reduce((acc, b) => acc + pc.bus[b].Pd * (s.loadScale[b] ?? 1), 0);
    const gens = pc.gen
      .map((g, i) => ({ g, i }))
      .filter(({ g, i }) => s.genOnline[i] && buses.includes(g.bus) && energized[g.bus]);
    if (!gens.length) continue;
    // slack = largest unit; the rest share the remaining demand by capacity
    const slack = gens.reduce((a, b) => (b.g.Pmax > a.g.Pmax ? b : a));
    const others = gens.filter((x) => x.i !== slack.i);
    const capOthers = others.reduce((a, x) => a + x.g.Pmax, 0);
    const want = Math.max(0, load * 1.03 - slack.g.Pmax * 0.6);
    const k = capOthers > 0 ? Math.min(1, want / capOthers) : 0;
    for (const o of others) s.genP[o.i] = Math.min(o.g.Pmax, o.g.Pmax * k);
    s.genP[slack.i] = 0; // slack bus balances
  }
}

function stepIsHealthy(r: SolveResult): boolean {
  if (!r.converged) return false;
  return !r.violations.some((v) => v.severity === "critical" && v.kind !== "unserved");
}

export interface PlanResult {
  steps: RestorationStep[];
  totalTimeMin: number;
  finalServedPct: number;
}

/**
 * Greedy black-start restoration sequencer.
 *
 * Each candidate switching action is validated with a full AC power flow;
 * actions that fail to converge or create a critical violation are rejected
 * and deferred, which mirrors step-by-step PSR sequencing studies.
 */
export async function planRestoration(
  pc: PowerCase,
  faulted: GridState,
  opts: PlanOptions,
  onProgress?: (pct: number, note: string) => void,
): Promise<PlanResult> {
  const target = targetScale(pc);
  let state = prepareRestorationStart(pc, faulted);
  const steps: RestorationStep[] = [];
  let t = 0;
  let guard = 0;
  const maxSteps = pc.branch.length * 3 + pc.bus.length * 3 + 60;
  const fails = new Map<string, number>();
  const MAX_FAILS = 3;
  const blocked = {
    has: (k: string) => (fails.get(k) ?? 0) >= MAX_FAILS,
    add: (k: string) => fails.set(k, (fails.get(k) ?? 0) + 1),
    clear: () => {
      for (const [k, v] of [...fails]) if (v < MAX_FAILS) fails.delete(k);
    },
  };

  const solve = (s: GridState) => solvePowerFlow(pc, s, { enforceQLimits: opts.enforceQLimits });

  const push = (
    action: RestorationAction,
    s: GridState,
    r: SolveResult,
    accepted: boolean,
  ) => {
    t += action.durationMin;
    const servedPct = r.totalLoad > 0 ? (r.servedLoad / r.totalLoad) * 100 : 100;
    const energizedPct = (r.energized.filter(Boolean).length / pc.bus.length) * 100;
    if (accepted) blocked.clear();
    steps.push({
      index: steps.length,
      timeMin: t,
      action,
      state: cloneState(s),
      result: r,
      servedPct,
      energizedPct,
      accepted,
    });
  };

  let current = solve(state);
  push(
    {
      kind: "observe",
      target: -1,
      label: "Post-disturbance state",
      detail: "Snapshot immediately after the disturbance is cleared.",
      durationMin: 0,
    },
    state,
    current,
    true,
  );

  const yieldTick = async () => {
    if (steps.length % 6 === 0) {
      onProgress?.(Math.min(99, (steps.length / maxSteps) * 100), "Sequencing…");
      await new Promise((r) => setTimeout(r, 0));
    }
  };

  // 1. Crank the black-start units
  for (const gi of opts.blackStart) {
    if (state.genOnline[gi]) continue;
    const next = cloneState(state);
    next.genOnline[gi] = true;
    next.genP[gi] = 0;
    const r = solve(next);
    state = next;
    current = r;
    push(
      {
        kind: "start_gen",
        target: gi,
        label: `Black-start unit at bus ${pc.gen[gi].bus + 1}`,
        detail: `Self-starting unit energises its own bus (${pc.gen[gi].Pmax.toFixed(0)} MW capability).`,
        durationMin: DUR.blackStartGen,
      },
      state,
      r,
      true,
    );
    await yieldTick();
  }

  // 2. Grow the energized network
  while (guard++ < maxSteps) {
    const energized = current.energized;
    const pendingLoad = pc.bus
      .map((_, i) => i)
      .filter((i) => energized[i] && pc.bus[i].Pd > 0 && state.loadScale[i] < target[i] - 1e-6);

    // 2a. energization candidates
    const candidates: Array<{ br: number; to: number; score: number }> = [];
    pc.branch.forEach((br, i) => {
      if (state.branchClosed[i]) return;
      const fE = energized[br.f];
      const tE = energized[br.t];
      if (fE === tE) return;
      const to = fE ? br.t : br.f;
      const hasGen = pc.gen.some((g, gi) => g.bus === to && !state.genOnline[gi]);
      const degree = pc.branch.filter((b) => b.f === to || b.t === to).length;
      const score =
        (hasGen ? 1000 : 0) + pc.bus[to].Pd * 2 + degree * 5 + pc.bus[to].baseKV * 0.05;
      candidates.push({ br: i, to, score });
    });
    candidates.sort((a, b) => b.score - a.score);

    let acted = false;

    for (const c of candidates) {
      if (blocked.has(`b${c.br}`)) continue;
      const next = cloneState(state);
      next.branchClosed[c.br] = true;
      next.loadScale[c.to] = 0;
      redispatch(pc, next, solvePowerFlow(pc, next, {}).energized);
      let r = solve(next);
      let ok = stepIsHealthy(r);
      let withLoad = 0;
      if (!ok && pc.bus[c.to].Pd > 0) {
        // Energising an unloaded section can push it above Vmax (Ferranti /
        // off-nominal tap). Operators counter this by picking up load with the
        // energisation, so retry the action with a load block attached.
        for (const frac of [0.35, 0.6, 1]) {
          const alt = cloneState(next);
          alt.loadScale[c.to] = frac;
          redispatch(pc, alt, solvePowerFlow(pc, alt, {}).energized);
          const ar = solve(alt);
          if (stepIsHealthy(ar)) {
            next.branchClosed = alt.branchClosed;
            next.loadScale = alt.loadScale;
            next.genP = alt.genP;
            next.genOnline = alt.genOnline;
            r = ar;
            ok = true;
            withLoad = pc.bus[c.to].Pd * frac;
            break;
          }
        }
      }
      if (!ok) {
        blocked.add(`b${c.br}`);
        continue;
      }

      state = next;
      current = r;
      push(
        {
          kind: "close_branch",
          target: c.br,
          label: `Energise ${pc.branch[c.br].f + 1}–${pc.branch[c.br].t + 1}`,
          detail:
            `Close breakers and back-feed bus ${c.to + 1} (${Math.round(pc.bus[c.to].baseKV)} kV).` +
            (withLoad > 0
              ? ` ${withLoad.toFixed(1)} MW picked up with the energisation to hold voltage down.`
              : ""),
          durationMin: DUR.branch,
        },
        state,
        r,
        true,
      );
      acted = true;
      await yieldTick();
      break;
    }

    if (!acted) {
      // 2b. start any offline unit that now has a live bus
      const gi = pc.gen.findIndex(
        (g, i) => !state.genOnline[i] && current.energized[g.bus] && !blocked.has(`g${i}`),
      );
      if (gi >= 0) {
        const next = cloneState(state);
        next.genOnline[gi] = true;
        next.genP[gi] = 0;
        redispatch(pc, next, current.energized);
        const r = solve(next);
        if (stepIsHealthy(r)) {
          state = next;
          current = r;
          push(
            {
              kind: "start_gen",
              target: gi,
              label: `Synchronise unit at bus ${pc.gen[gi].bus + 1}`,
              detail: `Cranking power available — unit synchronised (${pc.gen[gi].Pmax.toFixed(0)} MW).`,
              durationMin: DUR.gen,
            },
            state,
            r,
            true,
          );
          acted = true;
        } else {
          blocked.add(`g${gi}`);
          acted = true;
        }
        await yieldTick();
      }
    }

    if (!acted && pendingLoad.length) {
      // 2c. cold-load pickup within available headroom
      const cap = onlineCapacity(pc, state, current.energized);
      const headroom = cap * (1 - opts.reservePct / 100) - current.servedLoad;
      const maxBlock = (cap * opts.maxPickupPct) / 100;
      pendingLoad.sort((a, b) => pc.bus[b].Pd - pc.bus[a].Pd);
      let did = false;
      for (const bus of pendingLoad) {
        if (blocked.has(`l${bus}`)) continue;
        const full = pc.bus[bus].Pd * (target[bus] - state.loadScale[bus]);
        const allow = Math.min(full, Math.max(0, Math.min(headroom, maxBlock)));
        if (allow <= 0.05) break;
        const frac = allow / pc.bus[bus].Pd;
        const next = cloneState(state);
        next.loadScale[bus] = Math.min(target[bus], state.loadScale[bus] + frac);
        redispatch(pc, next, current.energized);
        const r = solve(next);
        if (!stepIsHealthy(r)) {
          blocked.add(`l${bus}`);
          continue;
        }
        state = next;
        current = r;
        push(
          {
            kind: "pickup_load",
            target: bus,
            amount: allow,
            label: `Pick up ${allow.toFixed(1)} MW at bus ${bus + 1}`,
            detail: `Cold-load pickup block, ${(next.loadScale[bus] * 100).toFixed(0)}% of nominal demand restored.`,
            durationMin: DUR.pickup,
          },
          state,
          r,
          true,
        );
        did = true;
        acted = true;
        await yieldTick();
        break;
      }
      if (!did && headroom <= 0.05) {
        // no headroom left; nothing else to do without more generation
        break;
      }
    }

    if (!acted) break;
  }

  // 3. Re-close remaining open ties to restore the meshed topology
  for (let i = 0; i < pc.branch.length; i++) {
    if (state.branchClosed[i]) continue;
    if (!current.energized[pc.branch[i].f] || !current.energized[pc.branch[i].t]) continue;
    const next = cloneState(state);
    next.branchClosed[i] = true;
    const r = solve(next);
    if (!stepIsHealthy(r)) continue;
    state = next;
    current = r;
    push(
      {
        kind: "close_branch",
        target: i,
        label: `Re-close tie ${pc.branch[i].f + 1}–${pc.branch[i].t + 1}`,
        detail: "Restores meshed operation and reduces loading on parallel paths.",
        durationMin: DUR.branch,
      },
      state,
      r,
      true,
    );
    await yieldTick();
  }

  // 4. Final load pickup on the now-meshed network (blocks are re-tried here)
  fails.clear();
  let stall = 0;
  while (stall < 4 && guard++ < maxSteps * 2) {
    const cap = onlineCapacity(pc, state, current.energized);
    const headroom = cap * (1 - opts.reservePct / 100) - current.servedLoad;
    const maxBlock = (cap * opts.maxPickupPct) / 100;
    if (headroom <= 0.05) break;
    const pending = pc.bus
      .map((_, i) => i)
      .filter(
        (i) =>
          current.energized[i] &&
          pc.bus[i].Pd > 0 &&
          state.loadScale[i] < target[i] - 1e-6 &&
          !blocked.has(`f${i}`),
      )
      .sort((a, b) => pc.bus[b].Pd - pc.bus[a].Pd);
    if (!pending.length) break;
    let did = false;
    for (const bus of pending) {
      const full = pc.bus[bus].Pd * (target[bus] - state.loadScale[bus]);
      const allow = Math.min(full, Math.max(0, Math.min(headroom, maxBlock)));
      if (allow <= 0.05) continue;
      const next = cloneState(state);
      next.loadScale[bus] = Math.min(target[bus], state.loadScale[bus] + allow / pc.bus[bus].Pd);
      redispatch(pc, next, current.energized);
      const r = solve(next);
      if (!stepIsHealthy(r)) {
        blocked.add(`f${bus}`);
        continue;
      }
      state = next;
      current = r;
      push(
        {
          kind: "pickup_load",
          target: bus,
          amount: allow,
          label: `Pick up ${allow.toFixed(1)} MW at bus ${bus + 1}`,
          detail: `Cold-load pickup block — ${(next.loadScale[bus] * 100).toFixed(0)}% of nominal demand restored.`,
          durationMin: DUR.pickup,
        },
        state,
        r,
        true,
      );
      did = true;
      await yieldTick();
      break;
    }
    stall = did ? 0 : stall + 1;
  }


  onProgress?.(100, "Plan ready");
  const last = steps[steps.length - 1];
  return {
    steps,
    totalTimeMin: t,
    finalServedPct: last ? last.servedPct : 0,
  };
}
