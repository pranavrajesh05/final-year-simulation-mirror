import type { GridState, PowerCase } from "./types";
import { isTransformer } from "./cases";

export type FaultKind =
  | "line_trip"
  | "transformer_trip"
  | "generator_trip"
  | "bus_fault"
  | "load_surge"
  | "storm"
  | "total_blackout";

export interface FaultEvent {
  id: string;
  kind: FaultKind;
  /** branch / gen / bus indices depending on kind */
  targets: number[];
  label: string;
  magnitude?: number;
}

export const FAULT_CATALOG: Array<{
  kind: FaultKind;
  title: string;
  description: string;
  targetType: "branch" | "transformer" | "gen" | "bus" | "none";
}> = [
  {
    kind: "line_trip",
    title: "Transmission line trip",
    description: "Open both breakers on an overhead line (permanent fault).",
    targetType: "branch",
  },
  {
    kind: "transformer_trip",
    title: "Transformer outage",
    description: "Remove a tap-changing / step-down transformer branch.",
    targetType: "transformer",
  },
  {
    kind: "generator_trip",
    title: "Generator trip",
    description: "Unit lockout — machine disconnects from its bus.",
    targetType: "gen",
  },
  {
    kind: "bus_fault",
    title: "Busbar fault",
    description: "Substation fault: every branch and unit at the bus is cleared.",
    targetType: "bus",
  },
  {
    kind: "load_surge",
    title: "Load surge",
    description: "Sudden demand increase across the system (cold-load style).",
    targetType: "none",
  },
  {
    kind: "storm",
    title: "N-k storm event",
    description: "Random simultaneous outage of k branches across the network.",
    targetType: "none",
  },
  {
    kind: "total_blackout",
    title: "Total blackout",
    description: "System collapse — all units offline, all breakers open.",
    targetType: "none",
  },
];

export function cloneState(s: GridState): GridState {
  return {
    branchClosed: [...s.branchClosed],
    genOnline: [...s.genOnline],
    loadScale: [...s.loadScale],
    genP: [...s.genP],
  };
}

export function applyFault(
  pc: PowerCase,
  state: GridState,
  event: FaultEvent,
): GridState {
  const s = cloneState(state);
  switch (event.kind) {
    case "line_trip":
    case "transformer_trip":
      for (const b of event.targets) s.branchClosed[b] = false;
      break;
    case "generator_trip":
      for (const g of event.targets) {
        s.genOnline[g] = false;
        s.genP[g] = 0;
      }
      break;
    case "bus_fault":
      for (const bus of event.targets) {
        pc.branch.forEach((br, i) => {
          if (br.f === bus || br.t === bus) s.branchClosed[i] = false;
        });
        pc.gen.forEach((g, i) => {
          if (g.bus === bus) {
            s.genOnline[i] = false;
            s.genP[i] = 0;
          }
        });
      }
      break;
    case "load_surge": {
      const f = event.magnitude ?? 1.25;
      for (let i = 0; i < s.loadScale.length; i++) s.loadScale[i] *= f;
      break;
    }
    case "storm":
      for (const b of event.targets) s.branchClosed[b] = false;
      break;
    case "total_blackout":
      s.branchClosed = s.branchClosed.map(() => false);
      s.genOnline = s.genOnline.map(() => false);
      s.genP = s.genP.map(() => 0);
      break;
  }
  return s;
}

export function randomStormTargets(pc: PowerCase, k: number, seed = Date.now()): number[] {
  let x = seed % 2147483647;
  const rnd = () => (x = (x * 48271) % 2147483647) / 2147483647;
  const pool = pc.branch.map((_, i) => i);
  const picked: number[] = [];
  while (picked.length < Math.min(k, pool.length)) {
    const idx = Math.floor(rnd() * pool.length);
    const [v] = pool.splice(idx, 1);
    picked.push(v);
  }
  return picked;
}

export function describeFault(pc: PowerCase, e: FaultEvent): string {
  switch (e.kind) {
    case "line_trip":
      return `Line ${pc.branch[e.targets[0]].f + 1}–${pc.branch[e.targets[0]].t + 1} tripped`;
    case "transformer_trip":
      return `Transformer ${pc.branch[e.targets[0]].f + 1}–${pc.branch[e.targets[0]].t + 1} out of service`;
    case "generator_trip":
      return `Unit at bus ${pc.gen[e.targets[0]].bus + 1} tripped`;
    case "bus_fault":
      return `Busbar fault at bus ${e.targets[0] + 1}`;
    case "load_surge":
      return `System load surge +${Math.round(((e.magnitude ?? 1.25) - 1) * 100)}%`;
    case "storm":
      return `Storm: ${e.targets.length} branches lost`;
    case "total_blackout":
      return "Total system blackout";
  }
}

export function faultAffectsTransformer(pc: PowerCase, e: FaultEvent): boolean {
  return (
    (e.kind === "line_trip" || e.kind === "storm" || e.kind === "transformer_trip") &&
    e.targets.some((t) => isTransformer(pc, t))
  );
}
