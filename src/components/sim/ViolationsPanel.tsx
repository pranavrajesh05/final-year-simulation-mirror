import type { Violation } from "@/lib/powerflow/types";
import { cn } from "@/lib/utils";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

interface ViolationsPanelProps {
  violations: Violation[];
  converged: boolean;
  className?: string;
}

export function ViolationsPanel({ violations, converged, className }: ViolationsPanelProps) {
  const critical = violations.filter((v) => v.severity === "critical");
  const warnings = violations.filter((v) => v.severity === "warning");

  return (
    <div className={cn("panel flex flex-col gap-2 p-4", className)}>
      <div className="flex items-center justify-between">
        <div>
          <p className="label-eyebrow">Operating limits</p>
          <h3 className="mt-0.5 text-sm font-semibold">Violations</h3>
        </div>
        <span
          className={cn(
            "rounded-md px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider",
            converged ? "bg-live-soft text-live" : "bg-fault-soft text-fault",
          )}
        >
          {converged ? "converged" : "diverged"}
        </span>
      </div>

      {!violations.length ? (
        <div className="flex items-center gap-2 rounded-md bg-live-soft/70 px-3 py-2.5 text-xs text-foreground/80">
          <CheckCircle2 className="size-4 text-live" />
          No voltage or thermal violations at this step.
        </div>
      ) : (
        <ul className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
          {[...critical, ...warnings].map((v, i) => (
            <li
              key={`${v.kind}-${v.ref}-${i}`}
              className={cn(
                "rounded-md px-2.5 py-2 text-xs leading-snug",
                v.severity === "critical" ? "bg-fault-soft/80" : "bg-warn-soft/80",
              )}
            >
              <div className="flex items-start gap-1.5">
                <AlertTriangle
                  className={cn(
                    "mt-0.5 size-3.5 shrink-0",
                    v.severity === "critical" ? "text-fault" : "text-warn",
                  )}
                />
                <div>
                  <p className="font-medium">{v.label}</p>
                  <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                    {v.kind} · {v.value.toFixed(3)} / limit {v.limit.toFixed(3)}
                  </p>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
