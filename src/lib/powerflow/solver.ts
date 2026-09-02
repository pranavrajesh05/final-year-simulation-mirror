/**
 * AC power-flow engine (Newton-Raphson, polar coordinates).
 *
 * Model is the standard MATPOWER/pandapower branch pi-model with off-nominal
 * tap ratio and phase shift, bus shunts, PV/PQ/slack bus typing and optional
 * generator Q-limit enforcement. Case data is exported directly from
 * pandapower's built-in IEEE cases, and this solver is regression-tested
 * against pandapower's own `runpp` results.
 */
import type {
  BranchFlow,
  GridState,
  IslandSummary,
  PowerCase,
  SolveResult,
  Violation,
} from "./types";

const TOL = 1e-8;
const MAX_ITER = 30;

interface Cx {
  re: number;
  im: number;
}

function inv(z: Cx): Cx {
  const d = z.re * z.re + z.im * z.im;
  return { re: z.re / d, im: -z.im / d };
}

export function makeInitialState(pc: PowerCase): GridState {
  return {
    branchClosed: pc.branch.map((b) => b.status === 1),
    genOnline: pc.gen.map((g) => g.status === 1),
    loadScale: pc.bus.map(() => 1),
    genP: pc.gen.map((g) => g.Pg),
  };
}

/** Connected components over closed branches, restricted to energizable buses. */
export function findIslands(pc: PowerCase, state: GridState): number[] {
  const n = pc.bus.length;
  const adj: number[][] = Array.from({ length: n }, () => []);
  pc.branch.forEach((br, i) => {
    if (!state.branchClosed[i]) return;
    adj[br.f].push(br.t);
    adj[br.t].push(br.f);
  });
  const comp = new Array<number>(n).fill(-1);
  let id = 0;
  for (let s = 0; s < n; s++) {
    if (comp[s] !== -1) continue;
    const stack = [s];
    comp[s] = id;
    while (stack.length) {
      const u = stack.pop()!;
      for (const v of adj[u]) {
        if (comp[v] === -1) {
          comp[v] = id;
          stack.push(v);
        }
      }
    }
    id++;
  }
  return comp;
}

interface IslandSolveInput {
  buses: number[];
  slack: number;
}

/** Dense LU solve of A x = b (A is n x n row-major). */
function luSolve(A: Float64Array, b: Float64Array, n: number): Float64Array | null {
  const x = Float64Array.from(b);
  const piv = new Int32Array(n);
  for (let i = 0; i < n; i++) piv[i] = i;
  for (let k = 0; k < n; k++) {
    let p = k;
    let max = Math.abs(A[k * n + k]);
    for (let i = k + 1; i < n; i++) {
      const v = Math.abs(A[i * n + k]);
      if (v > max) {
        max = v;
        p = i;
      }
    }
    if (max < 1e-14) return null;
    if (p !== k) {
      for (let j = 0; j < n; j++) {
        const t = A[k * n + j];
        A[k * n + j] = A[p * n + j];
        A[p * n + j] = t;
      }
      const t = x[k];
      x[k] = x[p];
      x[p] = t;
    }
    const pivVal = A[k * n + k];
    for (let i = k + 1; i < n; i++) {
      const f = A[i * n + k] / pivVal;
      if (f === 0) continue;
      A[i * n + k] = 0;
      for (let j = k + 1; j < n; j++) A[i * n + j] -= f * A[k * n + j];
      x[i] -= f * x[k];
    }
  }
  for (let i = n - 1; i >= 0; i--) {
    let s = x[i];
    for (let j = i + 1; j < n; j++) s -= A[i * n + j] * x[j];
    x[i] = s / A[i * n + i];
  }
  return x;
}

export interface SolveOptions {
  enforceQLimits?: boolean;
  flatStart?: boolean;
}

export function solvePowerFlow(
  pc: PowerCase,
  state: GridState,
  opts: SolveOptions = {},
): SolveResult {
  const n = pc.bus.length;
  const baseMVA = pc.baseMVA;
  const comp = findIslands(pc, state);

  // gens per bus
  const gensAtBus: number[][] = Array.from({ length: n }, () => []);
  pc.gen.forEach((g, i) => {
    if (state.genOnline[i]) gensAtBus[g.bus].push(i);
  });

  // Group buses by component
  const groups = new Map<number, number[]>();
  comp.forEach((c, bus) => {
    const arr = groups.get(c) ?? [];
    arr.push(bus);
    groups.set(c, arr);
  });

  const vm = new Array<number>(n).fill(0);
  const va = new Array<number>(n).fill(0);
  const energized = new Array<number>(n).fill(0).map(() => false);
  const island = new Array<number>(n).fill(-1);
  const genP = pc.gen.map(() => 0);
  const genQ = pc.gen.map(() => 0);
  const islands: IslandSummary[] = [];
  const violations: Violation[] = [];

  let overallConverged = true;
  let iterations = 0;
  let islandId = 0;

  for (const [, buses] of groups) {
    // pick slack: prefer original REF bus with an online gen, else biggest gen
    let slack = -1;
    let best = -Infinity;
    for (const b of buses) {
      for (const gi of gensAtBus[b]) {
        const score = (pc.bus[b].type === 3 ? 1e6 : 0) + pc.gen[gi].Pmax;
        if (score > best) {
          best = score;
          slack = b;
        }
      }
    }
    const load = buses.reduce(
      (s, b) => s + pc.bus[b].Pd * (state.loadScale[b] ?? 1),
      0,
    );
    if (slack < 0) {
      // de-energized island
      islands.push({ id: -1, buses, slack: null, gen: 0, load, converged: true });
      continue;
    }
    const id = islandId++;
    const res = solveIsland(pc, state, { buses, slack }, gensAtBus, opts);
    for (const b of buses) {
      island[b] = id;
      energized[b] = true;
    }
    res.vm.forEach((v, k) => (vm[buses[k]] = v));
    res.va.forEach((v, k) => (va[buses[k]] = (v * 180) / Math.PI));
    for (const [gi, p] of res.genP) genP[gi] = p;
    for (const [gi, q] of res.genQ) genQ[gi] = q;
    iterations = Math.max(iterations, res.iterations);
    if (!res.converged) overallConverged = false;
    islands.push({
      id,
      buses,
      slack,
      gen: res.genP.reduce((s, [, p]) => s + p, 0),
      load,
      converged: res.converged,
    });
    if (!res.converged) {
      violations.push({
        kind: "nonconvergence",
        ref: id,
        label: `Island ${id + 1} power flow did not converge`,
        value: res.iterations,
        limit: MAX_ITER,
        severity: "critical",
      });
    }
  }

  // Branch flows
  const branches: BranchFlow[] = pc.branch.map((br, i) => {
    const on = state.branchClosed[i] && energized[br.f] && energized[br.t];
    if (!on) {
      return {
        index: i,
        pFrom: 0,
        qFrom: 0,
        pTo: 0,
        qTo: 0,
        loss: 0,
        loadingPct: 0,
        energized: false,
      };
    }
    const ys = inv({ re: br.r, im: br.x });
    const tap = br.ratio === 0 ? 1 : br.ratio;
    const sh = (br.angle * Math.PI) / 180;
    const tr = { re: tap * Math.cos(sh), im: tap * Math.sin(sh) };
    const t2 = tap * tap;
    const bc = br.b / 2;
    const yff = { re: ys.re / t2, im: (ys.im + bc) / t2 };
    const ytt = { re: ys.re, im: ys.im + bc };
    // yft = -ys / conj(tr) ; ytf = -ys / tr
    const cdiv = (a: Cx, b: Cx): Cx => {
      const d = b.re * b.re + b.im * b.im;
      return { re: (a.re * b.re + a.im * b.im) / d, im: (a.im * b.re - a.re * b.im) / d };
    };
    const yft = cdiv({ re: -ys.re, im: -ys.im }, { re: tr.re, im: -tr.im });
    const ytf = cdiv({ re: -ys.re, im: -ys.im }, tr);
    const vf = { re: vm[br.f] * Math.cos((va[br.f] * Math.PI) / 180), im: vm[br.f] * Math.sin((va[br.f] * Math.PI) / 180) };
    const vt = { re: vm[br.t] * Math.cos((va[br.t] * Math.PI) / 180), im: vm[br.t] * Math.sin((va[br.t] * Math.PI) / 180) };
    const mul = (a: Cx, b: Cx): Cx => ({ re: a.re * b.re - a.im * b.im, im: a.re * b.im + a.im * b.re });
    const iF = { re: mul(yff, vf).re + mul(yft, vt).re, im: mul(yff, vf).im + mul(yft, vt).im };
    const iT = { re: mul(ytf, vf).re + mul(ytt, vt).re, im: mul(ytf, vf).im + mul(ytt, vt).im };
    const sF = mul(vf, { re: iF.re, im: -iF.im });
    const sT = mul(vt, { re: iT.re, im: -iT.im });
    const pFrom = sF.re * baseMVA;
    const qFrom = sF.im * baseMVA;
    const pTo = sT.re * baseMVA;
    const qTo = sT.im * baseMVA;
    const mvaF = Math.hypot(pFrom, qFrom);
    const mvaT = Math.hypot(pTo, qTo);
    const rate = br.rateA > 0 ? br.rateA : defaultRate(pc, br);
    return {
      index: i,
      pFrom,
      qFrom,
      pTo,
      qTo,
      loss: pFrom + pTo,
      loadingPct: (Math.max(mvaF, mvaT) / rate) * 100,
      energized: true,
    };
  });

  // Violations
  pc.bus.forEach((b, i) => {
    if (!energized[i]) return;
    if (vm[i] < b.Vmin) {
      violations.push({
        kind: "undervoltage",
        ref: i,
        label: `Bus ${i + 1} undervoltage`,
        value: vm[i],
        limit: b.Vmin,
        severity: vm[i] < b.Vmin - 0.05 ? "critical" : "warning",
      });
    } else if (vm[i] > b.Vmax) {
      violations.push({
        kind: "overvoltage",
        ref: i,
        label: `Bus ${i + 1} overvoltage`,
        value: vm[i],
        limit: b.Vmax,
        severity: vm[i] > b.Vmax + 0.05 ? "critical" : "warning",
      });
    }
  });
  branches.forEach((f, i) => {
    if (f.loadingPct > 100) {
      violations.push({
        kind: "overload",
        ref: i,
        label: `Branch ${pc.branch[i].f + 1}–${pc.branch[i].t + 1} overloaded`,
        value: f.loadingPct,
        limit: 100,
        severity: f.loadingPct > 120 ? "critical" : "warning",
      });
    }
  });

  const totalLoad = pc.bus.reduce((s, b) => s + b.Pd, 0);
  const servedLoad = pc.bus.reduce(
    (s, b, i) => s + (energized[i] ? b.Pd * (state.loadScale[i] ?? 1) : 0),
    0,
  );
  const totalGen = genP.reduce((s, p) => s + p, 0);
  const losses = branches.reduce((s, f) => s + f.loss, 0);

  if (totalLoad - servedLoad > 0.5) {
    violations.push({
      kind: "unserved",
      ref: -1,
      label: "Unserved load",
      value: totalLoad - servedLoad,
      limit: 0,
      severity: "critical",
    });
  }

  return {
    converged: overallConverged,
    iterations,
    vm,
    va,
    island,
    energized,
    branches,
    genP,
    genQ,
    totalGen,
    totalLoad,
    servedLoad,
    lostLoad: Math.max(0, totalLoad - servedLoad),
    losses,
    violations,
    islands,
  };
}

function defaultRate(pc: PowerCase, br: { f: number }) {
  // fall back to a nominal thermal rating when the case has none
  return Math.max(50, pc.bus[br.f].baseKV * 2);
}

interface IslandResult {
  converged: boolean;
  iterations: number;
  vm: number[];
  va: number[];
  genP: Array<[number, number]>;
  genQ: Array<[number, number]>;
}

function solveIsland(
  pc: PowerCase,
  state: GridState,
  input: IslandSolveInput,
  gensAtBus: number[][],
  opts: SolveOptions,
): IslandResult {
  const { buses, slack } = input;
  const n = buses.length;
  const idx = new Map<number, number>();
  buses.forEach((b, k) => idx.set(b, k));
  const baseMVA = pc.baseMVA;

  // Ybus (dense complex)
  const G = new Float64Array(n * n);
  const B = new Float64Array(n * n);
  const add = (i: number, j: number, g: number, b: number) => {
    G[i * n + j] += g;
    B[i * n + j] += b;
  };
  for (const b of buses) {
    const k = idx.get(b)!;
    add(k, k, pc.bus[b].Gs / baseMVA, pc.bus[b].Bs / baseMVA);
  }
  pc.branch.forEach((br, i) => {
    if (!state.branchClosed[i]) return;
    if (!idx.has(br.f) || !idx.has(br.t)) return;
    const f = idx.get(br.f)!;
    const t = idx.get(br.t)!;
    const ys = inv({ re: br.r, im: br.x });
    const tap = br.ratio === 0 ? 1 : br.ratio;
    const sh = (br.angle * Math.PI) / 180;
    const t2 = tap * tap;
    const bc = br.b / 2;
    add(f, f, ys.re / t2, (ys.im + bc) / t2);
    add(t, t, ys.re, ys.im + bc);
    // -ys / conj(tr) with tr = tap*e^{j sh}
    const c1re = tap * Math.cos(-sh);
    const c1im = tap * Math.sin(-sh);
    const d1 = c1re * c1re + c1im * c1im;
    add(
      f,
      t,
      (-ys.re * c1re - ys.im * c1im) / d1,
      (-ys.im * c1re + ys.re * c1im) / d1,
    );
    const c2re = tap * Math.cos(sh);
    const c2im = tap * Math.sin(sh);
    const d2 = c2re * c2re + c2im * c2im;
    add(
      t,
      f,
      (-ys.re * c2re - ys.im * c2im) / d2,
      (-ys.im * c2re + ys.re * c2im) / d2,
    );
  });

  // bus typing within island
  const type = new Array<number>(n).fill(1);
  const vmSet = new Array<number>(n).fill(1);
  const pSpec = new Float64Array(n);
  const qSpec = new Float64Array(n);

  for (const b of buses) {
    const k = idx.get(b)!;
    const scale = state.loadScale[b] ?? 1;
    pSpec[k] -= (pc.bus[b].Pd * scale) / baseMVA;
    qSpec[k] -= (pc.bus[b].Qd * scale) / baseMVA;
    const gl = gensAtBus[b];
    if (gl.length) {
      type[k] = b === slack ? 3 : 2;
      vmSet[k] = pc.gen[gl[0]].Vg;
      for (const gi of gl) pSpec[k] += (state.genP[gi] ?? pc.gen[gi].Pg) / baseMVA;
    }
    if (opts.flatStart === false) vmSet[k] = vmSet[k] || 1;
  }
  const slackK = idx.get(slack)!;
  type[slackK] = 3;

  const Vm = new Float64Array(n);
  const Va = new Float64Array(n);
  for (let k = 0; k < n; k++) Vm[k] = type[k] === 1 ? 1 : vmSet[k];
  // keep the original case's reference angle so results line up with pandapower
  const refAngle = (pc.bus[slack].Va * Math.PI) / 180;
  for (let k = 0; k < n; k++) Va[k] = refAngle;

  const qLimEnforced = new Array<boolean>(n).fill(false);
  let converged = false;
  let iter = 0;

  for (let pass = 0; pass < (opts.enforceQLimits ? 4 : 1); pass++) {
    const pq: number[] = [];
    const pv: number[] = [];
    for (let k = 0; k < n; k++) {
      if (k === slackK) continue;
      if (type[k] === 2) pv.push(k);
      else pq.push(k);
    }
    const npv = pv.length;
    const npq = pq.length;
    const m = npv + 2 * npq;
    converged = false;
    if (m === 0) {
      converged = true;
      break;
    }

    for (iter = 0; iter < MAX_ITER; iter++) {
      const { P, Q } = calcInjections(G, B, Vm, Va, n);
      const mis = new Float64Array(m);
      for (let a = 0; a < npv; a++) mis[a] = pSpec[pv[a]] - P[pv[a]];
      for (let a = 0; a < npq; a++) mis[npv + a] = pSpec[pq[a]] - P[pq[a]];
      for (let a = 0; a < npq; a++) mis[npv + npq + a] = qSpec[pq[a]] - Q[pq[a]];
      let maxMis = 0;
      for (let a = 0; a < m; a++) maxMis = Math.max(maxMis, Math.abs(mis[a]));
      if (maxMis < TOL) {
        converged = true;
        break;
      }
      const J = buildJacobian(G, B, Vm, Va, P, Q, pv, pq, n);
      const dx = luSolve(J, mis, m);
      if (!dx) break;
      for (let a = 0; a < npv; a++) Va[pv[a]] += dx[a];
      for (let a = 0; a < npq; a++) Va[pq[a]] += dx[npv + a];
      for (let a = 0; a < npq; a++) Vm[pq[a]] += dx[npv + npq + a];
      for (let k = 0; k < n; k++) if (!Number.isFinite(Vm[k]) || Vm[k] <= 0.01) Vm[k] = 0.01;
    }

    if (!opts.enforceQLimits || !converged) break;

    // Q-limit check
    let switched = false;
    const { Q } = calcInjections(G, B, Vm, Va, n);
    for (let k = 0; k < n; k++) {
      if (type[k] !== 2 || qLimEnforced[k]) continue;
      const bus = buses[k];
      const gl = gensAtBus[bus];
      const qmax = gl.reduce((s, gi) => s + pc.gen[gi].Qmax, 0) / baseMVA;
      const qmin = gl.reduce((s, gi) => s + pc.gen[gi].Qmin, 0) / baseMVA;
      const qGen = Q[k] + (pc.bus[bus].Qd * (state.loadScale[bus] ?? 1)) / baseMVA;
      if (qGen > qmax + 1e-6) {
        qSpec[k] = qmax - (pc.bus[bus].Qd * (state.loadScale[bus] ?? 1)) / baseMVA;
        type[k] = 1;
        qLimEnforced[k] = true;
        switched = true;
      } else if (qGen < qmin - 1e-6) {
        qSpec[k] = qmin - (pc.bus[bus].Qd * (state.loadScale[bus] ?? 1)) / baseMVA;
        type[k] = 1;
        qLimEnforced[k] = true;
        switched = true;
      }
    }
    if (!switched) break;
  }

  // Final injections -> generator outputs
  const { P, Q } = calcInjections(G, B, Vm, Va, n);
  const genPOut: Array<[number, number]> = [];
  const genQOut: Array<[number, number]> = [];
  for (const b of buses) {
    const k = idx.get(b)!;
    const gl = gensAtBus[b];
    if (!gl.length) continue;
    const scale = state.loadScale[b] ?? 1;
    const pTot = (P[k] + (pc.bus[b].Pd * scale) / baseMVA) * baseMVA;
    const qTot = (Q[k] + (pc.bus[b].Qd * scale) / baseMVA) * baseMVA;
    // distribute across gens at the bus proportional to Pmax
    const sumMax = gl.reduce((s, gi) => s + Math.max(pc.gen[gi].Pmax, 1), 0);
    gl.forEach((gi) => {
      const w = Math.max(pc.gen[gi].Pmax, 1) / sumMax;
      genPOut.push([gi, k === slackK ? pTot * w : (state.genP[gi] ?? pc.gen[gi].Pg)]);
      genQOut.push([gi, qTot * w]);
    });
  }

  return {
    converged,
    iterations: iter + 1,
    vm: Array.from(Vm),
    va: Array.from(Va),
    genP: genPOut,
    genQ: genQOut,
  };
}

function calcInjections(
  G: Float64Array,
  B: Float64Array,
  Vm: Float64Array,
  Va: Float64Array,
  n: number,
) {
  const P = new Float64Array(n);
  const Q = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    let p = 0;
    let q = 0;
    for (let j = 0; j < n; j++) {
      const g = G[i * n + j];
      const b = B[i * n + j];
      if (g === 0 && b === 0) continue;
      const d = Va[i] - Va[j];
      const c = Math.cos(d);
      const s = Math.sin(d);
      p += Vm[j] * (g * c + b * s);
      q += Vm[j] * (g * s - b * c);
    }
    P[i] = Vm[i] * p;
    Q[i] = Vm[i] * q;
  }
  return { P, Q };
}

function buildJacobian(
  G: Float64Array,
  B: Float64Array,
  Vm: Float64Array,
  Va: Float64Array,
  P: Float64Array,
  Q: Float64Array,
  pv: number[],
  pq: number[],
  n: number,
): Float64Array {
  const npv = pv.length;
  const npq = pq.length;
  const m = npv + 2 * npq;
  const J = new Float64Array(m * m);
  const angRows = [...pv, ...pq];

  const dPdA = (i: number, j: number) => {
    if (i === j) return -Q[i] - B[i * n + i] * Vm[i] * Vm[i];
    const d = Va[i] - Va[j];
    return Vm[i] * Vm[j] * (G[i * n + j] * Math.sin(d) - B[i * n + j] * Math.cos(d));
  };
  const dPdV = (i: number, j: number) => {
    if (i === j) return P[i] / Vm[i] + G[i * n + i] * Vm[i];
    const d = Va[i] - Va[j];
    return Vm[i] * (G[i * n + j] * Math.cos(d) + B[i * n + j] * Math.sin(d));
  };
  const dQdA = (i: number, j: number) => {
    if (i === j) return P[i] - G[i * n + i] * Vm[i] * Vm[i];
    const d = Va[i] - Va[j];
    return -Vm[i] * Vm[j] * (G[i * n + j] * Math.cos(d) + B[i * n + j] * Math.sin(d));
  };
  const dQdV = (i: number, j: number) => {
    if (i === j) return Q[i] / Vm[i] - B[i * n + i] * Vm[i];
    const d = Va[i] - Va[j];
    return Vm[i] * (G[i * n + j] * Math.sin(d) - B[i * n + j] * Math.cos(d));
  };

  for (let a = 0; a < angRows.length; a++) {
    const i = angRows[a];
    for (let b = 0; b < angRows.length; b++) J[a * m + b] = dPdA(i, angRows[b]);
    for (let b = 0; b < npq; b++) J[a * m + angRows.length + b] = dPdV(i, pq[b]);
  }
  for (let a = 0; a < npq; a++) {
    const i = pq[a];
    const row = angRows.length + a;
    for (let b = 0; b < angRows.length; b++) J[row * m + b] = dQdA(i, angRows[b]);
    for (let b = 0; b < npq; b++) J[row * m + angRows.length + b] = dQdV(i, pq[b]);
  }
  return J;
}
