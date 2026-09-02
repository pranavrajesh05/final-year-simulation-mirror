export interface BusData {
  i: number;
  type: number; // 1 PQ, 2 PV, 3 REF, 4 isolated
  Pd: number;
  Qd: number;
  Gs: number;
  Bs: number;
  area: number;
  Vm: number;
  Va: number;
  baseKV: number;
  Vmax: number;
  Vmin: number;
  x: number;
  y: number;
}

export interface BranchData {
  f: number;
  t: number;
  r: number;
  x: number;
  b: number;
  rateA: number;
  ratio: number;
  angle: number;
  status: number;
}

export interface GenData {
  bus: number;
  Pg: number;
  Qg: number;
  Qmax: number;
  Qmin: number;
  Vg: number;
  mBase: number;
  status: number;
  Pmax: number;
  Pmin: number;
}

export interface PowerCase {
  name: string;
  baseMVA: number;
  bus: BusData[];
  branch: BranchData[];
  gen: GenData[];
}

/** Mutable operating state layered on top of the immutable case data. */
export interface GridState {
  /** breaker closed per branch index */
  branchClosed: boolean[];
  /** generator online per gen index */
  genOnline: boolean[];
  /** load pickup fraction 0..1 per bus index */
  loadScale: number[];
  /** dispatched active power per gen index, MW (slack overrides) */
  genP: number[];
}

export interface BranchFlow {
  index: number;
  pFrom: number;
  qFrom: number;
  pTo: number;
  qTo: number;
  loss: number;
  loadingPct: number;
  energized: boolean;
}

export interface SolveResult {
  converged: boolean;
  iterations: number;
  vm: number[];
  va: number[]; // degrees
  /** island id per bus, -1 = de-energized */
  island: number[];
  energized: boolean[];
  branches: BranchFlow[];
  /** MW injected per gen index */
  genP: number[];
  genQ: number[];
  totalGen: number;
  totalLoad: number;
  servedLoad: number;
  lostLoad: number;
  losses: number;
  violations: Violation[];
  islands: IslandSummary[];
}

export interface IslandSummary {
  id: number;
  buses: number[];
  slack: number | null;
  gen: number;
  load: number;
  converged: boolean;
}

export interface Violation {
  kind: "undervoltage" | "overvoltage" | "overload" | "unserved" | "nonconvergence";
  ref: number;
  label: string;
  value: number;
  limit: number;
  severity: "warning" | "critical";
}
