"use client";

import React, { useEffect, useMemo, useState } from "react";
import { getNetwork } from "@/lib/api";
import type { NetworkInfo } from "@/lib/api";

export type ProxyLineState = "out" | "derated" | "restored" | "selected" | null;

interface Props {
  proxyLineIds: number[];
  lineStates?: Record<number, ProxyLineState>;
  /** Line split into two parallel circuits; the 2nd circuit is not in /network. */
  splitLineId?: number | null;
  height?: number;
}

const OUT = "#EF4444";
const DERATED = "#F59E0B";
const RESTORED = "#10B981";
const IDLE = "#CBD5E1";
const BUS = "#94A3B8";

const STATE_COLOR: Record<string, string> = { out: OUT, derated: DERATED, restored: RESTORED, selected: "#3B82F6" };

export default function ProxyNetworkMap({ proxyLineIds, lineStates = {}, splitLineId = null, height = 320 }: Props) {
  const [net, setNet] = useState<NetworkInfo | null>(null);

  useEffect(() => {
    getNetwork().then(setNet).catch(() => setNet(null));
  }, []);

  const layout = useMemo(() => {
    if (!net) return null;
    const pts = Object.entries(net.positions).map(([id, [x, y]]) => ({ id: Number(id), x, y }));
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    const minX = Math.min(...xs), maxX = Math.max(...xs);
    const minY = Math.min(...ys), maxY = Math.max(...ys);
    const pad = 28;
    const W = 560, H = height;
    const sx = (W - pad * 2) / (maxX - minX || 1);
    const sy = (H - pad * 2) / (maxY - minY || 1);
    const s = Math.min(sx, sy);
    const ox = (W - (maxX - minX) * s) / 2;
    const oy = (H - (maxY - minY) * s) / 2;
    const pos: Record<number, { x: number; y: number }> = {};
    for (const p of pts) pos[p.id] = { x: ox + (p.x - minX) * s, y: oy + (p.y - minY) * s };
    return { pos, W, H };
  }, [net, height]);

  if (!net || !layout) {
    return (
      <div style={{ height, display: "flex", alignItems: "center", justifyContent: "center", background: "#F8FAFC", border: "1px solid var(--border)", borderRadius: 8, color: "#94A3B8", fontSize: 12 }}>
        Loading network
      </div>
    );
  }

  const { pos, W, H } = layout;
  const selected = new Set(proxyLineIds);
  const lines = (net.elements.lines ?? []) as { id: number; name: string; from_bus: number; to_bus: number }[];

  const statusOf = (id: number): string => {
    if (!selected.has(id)) return "context";
    return lineStates[id] ?? "out";
  };

  const selectedBuses = new Set<number>();
  for (const l of lines) if (selected.has(l.id) || l.id === splitLineId) { selectedBuses.add(l.from_bus); selectedBuses.add(l.to_bus); }

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ background: "#F8FAFC", borderRadius: 8, border: "1px solid var(--border)", display: "block" }}>
        {lines.map((l) => {
          const a = pos[l.from_bus], b = pos[l.to_bus];
          if (!a || !b) return null;
          const st = statusOf(l.id);
          if (st === "context") {
            return <line key={l.id} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={IDLE} strokeWidth={1} />;
          }
          if (splitLineId != null && l.id === splitLineId) {
            // Double-circuit split: both circuits share these buses, so bow them
            // apart to show two physically distinct circuits on one corridor.
            const [idA, idB] = proxyLineIds;
            const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
            const dx = b.x - a.x, dy = b.y - a.y;
            const len = Math.hypot(dx, dy) || 1;
            const nx = (-dy / len) * 9, ny = (dx / len) * 9;
            return (
              <g key={`split-${l.id}`}>
                {[{ id: idA, sx: nx, sy: ny }, { id: idB, sx: -nx, sy: -ny }].map(({ id, sx, sy }) => {
                  const cst = lineStates[id] ?? "out";
                  const color = STATE_COLOR[cst] ?? OUT;
                  const d = `M ${a.x} ${a.y} Q ${mx + sx} ${my + sy} ${b.x} ${b.y}`;
                  return (
                    <g key={id}>
                      <path d={d} fill="none" stroke={color} strokeWidth={9} opacity={0.2} strokeLinecap="round" />
                      <path d={d} fill="none" stroke={color} strokeWidth={3.5} strokeLinecap="round"
                        strokeDasharray={cst === "out" ? "9 5" : cst === "derated" ? "3 3" : undefined} />
                      <text x={mx + sx * 2.1} y={my + sy * 2.1} textAnchor="middle" fontSize={12} fontWeight={800}
                        fill={color} stroke="#F8FAFC" strokeWidth={3.5} paintOrder="stroke">
                        L{id}
                      </text>
                    </g>
                  );
                })}
              </g>
            );
          }
          const color = STATE_COLOR[st] ?? OUT;
          return (
            <g key={l.id}>
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={color} strokeWidth={9} opacity={0.2} strokeLinecap="round" />
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={color} strokeWidth={3.5}
                strokeDasharray={st === "out" ? "9 5" : st === "derated" ? "3 3" : undefined} strokeLinecap="round" />
              <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 8} textAnchor="middle" fontSize={13} fontWeight={800} fill={color}
                stroke="#F8FAFC" strokeWidth={3.5} paintOrder="stroke">
                L{l.id}
              </text>
            </g>
          );
        })}

        {Object.entries(pos).map(([id, p]) => {
          const bid = Number(id);
          const hot = selectedBuses.has(bid);
          return (
            <g key={id}>
              <circle cx={p.x} cy={p.y} r={hot ? 7 : 2.5} fill={hot ? "#FFFFFF" : BUS} stroke={hot ? "#1E293B" : "none"} strokeWidth={hot ? 2 : 0} />
              {hot && (
                <text x={p.x} y={p.y + 3.5} textAnchor="middle" fontSize={8} fontWeight={800} fill="#1E293B">{bid}</text>
              )}
            </g>
          );
        })}
      </svg>

      <div style={{ display: "flex", gap: 14, marginTop: 8, flexWrap: "wrap", fontSize: 11, color: "var(--text-muted)" }}>
        {[
          { c: OUT, label: "Out", dash: "9 5" },
          { c: DERATED, label: "Derated", dash: "3 3" },
          { c: RESTORED, label: "Restored", dash: "" },
          { c: IDLE, label: "Healthy", dash: "" },
        ].concat(splitLineId != null ? [{ c: "#64748B", label: "2 parallel circuits, 1 corridor", dash: "" }] : []).map(({ c, label, dash }) => (
          <span key={label} style={{ display: "flex", alignItems: "center", gap: 5 }}>
            <svg width={18} height={4}><line x1={0} y1={2} x2={18} y2={2} stroke={c} strokeWidth={3} strokeDasharray={dash || undefined} /></svg>
            {label}
          </span>
        ))}
      </div>
    </div>
  );
}
