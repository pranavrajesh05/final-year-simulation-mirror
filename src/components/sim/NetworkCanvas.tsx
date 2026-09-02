import { useMemo } from "react";

import { isTransformer } from "@/lib/powerflow/cases";
import type { PowerCase, SolveResult } from "@/lib/powerflow/types";
import { cn } from "@/lib/utils";

interface NetworkCanvasProps {
  pc: PowerCase;
  result: SolveResult;
  branchClosed: boolean[];
  genOnline: boolean[];
  highlightBranches?: number[];
  highlightBuses?: number[];
  interactive?: boolean;
  onBranchClick?: (i: number) => void;
  onBusClick?: (i: number) => void;
  onGenClick?: (i: number) => void;
  className?: string;
}

function voltageColor(vm: number, energized: boolean): string {
  if (!energized) return "var(--dead)";
  if (vm < 0.94) return "var(--fault)";
  if (vm < 0.97) return "var(--warn)";
  if (vm > 1.06) return "var(--warn)";
  return "var(--live)";
}

export function NetworkCanvas({
  pc,
  result,
  branchClosed,
  genOnline,
  highlightBranches = [],
  highlightBuses = [],
  interactive = false,
  onBranchClick,
  onBusClick,
  onGenClick,
  className,
}: NetworkCanvasProps) {
  const layout = useMemo(() => {
    const pad = 36;
    const W = 960;
    const H = 620;
    const xs = pc.bus.map((b) => b.x);
    const ys = pc.bus.map((b) => b.y);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const dx = Math.max(1e-6, maxX - minX);
    const dy = Math.max(1e-6, maxY - minY);
    const pts = pc.bus.map((b) => ({
      x: pad + ((b.x - minX) / dx) * (W - pad * 2),
      y: pad + ((maxY - b.y) / dy) * (H - pad * 2),
    }));
    return { W, H, pts };
  }, [pc]);

  const genAtBus = useMemo(() => {
    const m = new Map<number, number[]>();
    pc.gen.forEach((g, i) => {
      const arr = m.get(g.bus) ?? [];
      arr.push(i);
      m.set(g.bus, arr);
    });
    return m;
  }, [pc]);

  return (
    <svg
      viewBox={`0 0 ${layout.W} ${layout.H}`}
      className={cn("h-full w-full select-none", className)}
      role="img"
      aria-label="Power network topology"
    >
      <defs>
        <pattern id="grid-dot" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r="0.8" fill="var(--grid-line)" />
        </pattern>
        <filter id="soft-glow" x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="2.2" result="b" />
          <feMerge>
            <feMergeNode in="b" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      <rect width={layout.W} height={layout.H} fill="url(#grid-dot)" opacity={0.55} />
      <rect
        width={layout.W}
        height={layout.H}
        fill="url(#grid-dot)"
        style={{
          background:
            "radial-gradient(ellipse at 50% 40%, oklch(0.98 0.01 250) 0%, transparent 70%)",
        }}
      />

      {/* Branches */}
      {pc.branch.map((br, i) => {
        const a = layout.pts[br.f]!;
        const b = layout.pts[br.t]!;
        const closed = branchClosed[i];
        const flow = result.branches[i];
        const live = closed && !!flow?.energized;
        const xfmr = isTransformer(pc, i);
        const hi = highlightBranches.includes(i);
        const loading = flow?.loadingPct ?? 0;
        const overload = live && loading > 100;
        const stroke = !closed
          ? "var(--fault)"
          : !live
            ? "var(--dead)"
            : overload
              ? "var(--warn)"
              : "var(--live)";
        const midX = (a.x + b.x) / 2;
        const midY = (a.y + b.y) / 2;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.hypot(dx, dy) || 1;
        const nx = -dy / len;
        const ny = dx / len;
        const offset = xfmr ? 0 : 0;

        return (
          <g key={`br-${i}`}>
            <line
              x1={a.x + nx * offset}
              y1={a.y + ny * offset}
              x2={b.x + nx * offset}
              y2={b.y + ny * offset}
              stroke={stroke}
              strokeWidth={hi ? 3.6 : xfmr ? 2.4 : 1.7}
              strokeOpacity={closed ? (live ? 0.9 : 0.35) : 0.75}
              strokeDasharray={!closed ? "5 4" : undefined}
              className={cn(live && "animate-[flow_1.1s_linear_infinite]")}
              style={
                live
                  ? {
                      strokeDasharray: "8 8",
                      strokeDashoffset: 0,
                    }
                  : undefined
              }
              onClick={(e) => {
                e.stopPropagation();
                onBranchClick?.(i);
              }}
              cursor={interactive ? "pointer" : "default"}
            />
            {xfmr && (
              <g transform={`translate(${midX},${midY})`}>
                <circle
                  r={5.5}
                  fill="var(--background)"
                  stroke={stroke}
                  strokeWidth={1.4}
                  opacity={0.95}
                />
                <circle r={2.2} fill={stroke} opacity={0.85} />
              </g>
            )}
            {hi && (
              <circle
                cx={midX}
                cy={midY}
                r={10}
                fill="var(--fault-soft)"
                stroke="var(--fault)"
                strokeWidth={1}
                className="animate-[breathe_2.4s_var(--ease-smooth)_infinite]"
              />
            )}
          </g>
        );
      })}

      {/* Buses */}
      {pc.bus.map((bus, i) => {
        const p = layout.pts[i]!;
        const live = result.energized[i];
        const vm = result.vm[i] ?? 1;
        const color = voltageColor(vm, live);
        const gens = genAtBus.get(i) ?? [];
        const hasGen = gens.length > 0;
        const onlineGen = gens.some((gi) => genOnline[gi]);
        const hi = highlightBuses.includes(i);
        const r = hasGen ? 8.5 : bus.Pd > 0 ? 6.5 : 5;

        return (
          <g
            key={`bus-${i}`}
            transform={`translate(${p.x},${p.y})`}
            onClick={(e) => {
              e.stopPropagation();
              if (hasGen && interactive) {
                onGenClick?.(gens[0]!);
              } else if (bus.Pd > 0 && interactive) {
                onBusClick?.(i);
              } else {
                onBusClick?.(i);
              }
            }}
            cursor={interactive ? "pointer" : "default"}
          >
            {live && (
              <circle
                r={r + 6}
                fill={color}
                opacity={0.18}
                className="animate-[breathe_2.4s_var(--ease-smooth)_infinite]"
              />
            )}
            {hi && (
              <circle
                r={r + 10}
                fill="none"
                stroke="var(--signal)"
                strokeWidth={1.5}
                className="animate-[ping-soft_1.8s_var(--ease-smooth)_infinite]"
              />
            )}
            {hasGen ? (
              <rect
                x={-r}
                y={-r}
                width={r * 2}
                height={r * 2}
                rx={2}
                fill={onlineGen && live ? color : "var(--background)"}
                stroke={onlineGen ? color : "var(--fault)"}
                strokeWidth={1.8}
                filter={onlineGen && live ? "url(#soft-glow)" : undefined}
              />
            ) : (
              <circle
                r={r}
                fill={live ? color : "var(--background)"}
                stroke={color}
                strokeWidth={1.6}
                filter={live ? "url(#soft-glow)" : undefined}
              />
            )}
            <text
              y={r + 11}
              textAnchor="middle"
              className="fill-muted-foreground"
              style={{ fontSize: 9, fontFamily: "var(--font-mono)" }}
            >
              {i + 1}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
