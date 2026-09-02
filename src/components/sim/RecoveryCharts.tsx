import { cn } from "@/lib/utils";

export interface SeriesPoint {
  step: number;
  timeMin: number;
  served: number;
  energized: number;
  vmin: number;
  vmax: number;
  label: string;
}

interface RecoveryChartsProps {
  data: SeriesPoint[];
  activeStep: number;
  className?: string;
}

function Sparkline({
  title,
  data,
  activeStep,
  series,
  yMin,
  yMax,
  yFmt,
}: {
  title: string;
  data: SeriesPoint[];
  activeStep: number;
  series: Array<{ key: keyof SeriesPoint; color: string; dashed?: boolean }>;
  yMin: number;
  yMax: number;
  yFmt: (n: number) => string;
}) {
  const W = 420;
  const H = 150;
  const padL = 36;
  const padR = 12;
  const padT = 14;
  const padB = 22;
  const n = Math.max(1, data.length - 1);
  const x = (i: number) => padL + (i / n) * (W - padL - padR);
  const y = (v: number) => padT + (1 - (v - yMin) / (yMax - yMin || 1)) * (H - padT - padB);

  return (
    <div className="panel p-3">
      <p className="label-eyebrow mb-1">{title}</p>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-[150px] w-full" role="img">
        <line x1={padL} y1={padT} x2={padL} y2={H - padB} stroke="var(--border)" />
        <line x1={padL} y1={H - padB} x2={W - padR} y2={H - padB} stroke="var(--border)" />
        <text x={4} y={padT + 4} className="fill-muted-foreground" style={{ fontSize: 9, fontFamily: "var(--font-mono)" }}>
          {yFmt(yMax)}
        </text>
        <text x={4} y={H - padB} className="fill-muted-foreground" style={{ fontSize: 9, fontFamily: "var(--font-mono)" }}>
          {yFmt(yMin)}
        </text>
        {series.map((s) => {
          const pts = data
            .map((d, i) => {
              const v = d[s.key];
              if (typeof v !== "number") return null;
              return `${x(i)},${y(v)}`;
            })
            .filter(Boolean)
            .join(" ");
          return (
            <polyline
              key={String(s.key)}
              fill="none"
              stroke={s.color}
              strokeWidth={s.dashed ? 1.5 : 2.2}
              strokeDasharray={s.dashed ? "5 4" : undefined}
              points={pts}
            />
          );
        })}
        {data[activeStep] && (
          <circle
            cx={x(activeStep)}
            cy={y(Number(data[activeStep]![series[0]!.key]))}
            r={5}
            fill="var(--signal)"
            stroke="var(--background)"
            strokeWidth={2}
          />
        )}
      </svg>
    </div>
  );
}

export function RecoveryCharts({ data, activeStep, className }: RecoveryChartsProps) {
  return (
    <div className={cn("grid gap-3 md:grid-cols-2", className)}>
      <Sparkline
        title="Served load & energisation"
        data={data}
        activeStep={activeStep}
        yMin={0}
        yMax={100}
        yFmt={(n) => `${n}%`}
        series={[
          { key: "served", color: "var(--live)" },
          { key: "energized", color: "var(--signal)", dashed: true },
        ]}
      />
      <Sparkline
        title="Voltage envelope (pu)"
        data={data}
        activeStep={activeStep}
        yMin={0.85}
        yMax={1.15}
        yFmt={(n) => n.toFixed(2)}
        series={[
          { key: "vmin", color: "var(--fault)" },
          { key: "vmax", color: "var(--live)" },
        ]}
      />
    </div>
  );
}
