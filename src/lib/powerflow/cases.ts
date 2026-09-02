import raw from "@/data/ieee-cases.json";
import type { PowerCase } from "./types";

export const CASES = raw as unknown as Record<string, PowerCase>;

export type CaseId = "case14" | "case30" | "case57" | "case118";

export interface CaseMeta {
  id: CaseId;
  label: string;
  short: string;
  blurb: string;
}

export const CASE_LIST: CaseMeta[] = [
  {
    id: "case14",
    label: "IEEE 14-Bus",
    short: "14",
    blurb: "Compact benchmark — fast to iterate on restoration logic.",
  },
  {
    id: "case30",
    label: "IEEE 30-Bus",
    short: "30",
    blurb: "Classic meshed transmission test system.",
  },
  {
    id: "case57",
    label: "IEEE 57-Bus",
    short: "57",
    blurb: "AEP reduced equivalent — 80 branches, 17 transformers, 7 units.",
  },
  {
    id: "case118",
    label: "IEEE 118-Bus",
    short: "118",
    blurb: "Large restoration benchmark — 186 branches, 54 units.",
  },
];

export function isTransformer(pc: PowerCase, idx: number): boolean {
  const br = pc.branch[idx];
  const kvF = pc.bus[br.f].baseKV;
  const kvT = pc.bus[br.t].baseKV;
  return Math.abs(kvF - kvT) > 0.01 || (br.ratio !== 0 && Math.abs(br.ratio - 1) > 1e-6);
}

export function transformerIndices(pc: PowerCase): number[] {
  return pc.branch.map((_, i) => i).filter((i) => isTransformer(pc, i));
}

export function lineIndices(pc: PowerCase): number[] {
  return pc.branch.map((_, i) => i).filter((i) => !isTransformer(pc, i));
}

export function branchLabel(pc: PowerCase, i: number): string {
  const br = pc.branch[i];
  const kind = isTransformer(pc, i) ? "TR" : "LN";
  return `${kind} ${br.f + 1}–${br.t + 1}`;
}

export function deviceLabel(pc: PowerCase, i: number): string {
  const br = pc.branch[i];
  if (!isTransformer(pc, i)) return `Overhead line ${br.f + 1}–${br.t + 1}`;
  const kvF = pc.bus[br.f].baseKV;
  const kvT = pc.bus[br.t].baseKV;
  if (Math.abs(kvF - kvT) > 0.01) {
    return `${Math.round(Math.max(kvF, kvT))}/${Math.round(Math.min(kvF, kvT))} kV transformer ${br.f + 1}–${br.t + 1}`;
  }
  return `Tap-changing transformer ${br.f + 1}–${br.t + 1} (a=${br.ratio.toFixed(3)})`;
}

export function busLabel(pc: PowerCase, i: number): string {
  return `Bus ${i + 1} · ${Math.round(pc.bus[i].baseKV)} kV`;
}

/** Buses that host at least one generator. */
export function genBuses(pc: PowerCase): number[] {
  return [...new Set(pc.gen.map((g) => g.bus))].sort((a, b) => a - b);
}

/**
 * IEEE cases do not tag black-start capability, so — as in the restoration
 * literature — we assume the largest units plus the reference unit are
 * black-start capable. Users can change this in the UI.
 */
export function defaultBlackStart(pc: PowerCase): number[] {
  const ranked = pc.gen
    .map((g, i) => ({ i, score: (pc.bus[g.bus].type === 3 ? 1e6 : 0) + g.Pmax }))
    .sort((a, b) => b.score - a.score);
  const count = Math.max(1, Math.round(pc.gen.length * 0.3));
  return ranked.slice(0, count).map((r) => r.i);
}
