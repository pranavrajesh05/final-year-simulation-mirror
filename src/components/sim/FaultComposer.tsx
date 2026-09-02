import {
  FAULT_CATALOG,
  type FaultKind,
} from "@/lib/powerflow/faults";
import {
  branchLabel,
  lineIndices,
  transformerIndices,
} from "@/lib/powerflow/cases";
import type { PowerCase } from "@/lib/powerflow/types";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useMemo, useState } from "react";
import { Zap, CloudLightning, CircleOff, Activity } from "lucide-react";

interface FaultComposerProps {
  pc: PowerCase;
  disabled?: boolean;
  onInduce: (kind: FaultKind, targets: number[], magnitude?: number) => void;
}

export function FaultComposer({ pc, disabled = false, onInduce }: FaultComposerProps) {
  const [kind, setKind] = useState<FaultKind>("total_blackout");
  const [target, setTarget] = useState<string>("0");
  const [stormK, setStormK] = useState("8");
  const [surge, setSurge] = useState("1.25");

  const catalog = FAULT_CATALOG.find((f) => f.kind === kind)!;
  const lines = useMemo(() => lineIndices(pc), [pc]);
  const xfmrs = useMemo(() => transformerIndices(pc), [pc]);

  const targetOptions = useMemo(() => {
    switch (catalog.targetType) {
      case "branch":
        return lines.map((i) => ({ value: String(i), label: branchLabel(pc, i) }));
      case "transformer":
        return xfmrs.map((i) => ({ value: String(i), label: branchLabel(pc, i) }));
      case "gen":
        return pc.gen.map((g, i) => ({
          value: String(i),
          label: `Unit ${i + 1} @ bus ${g.bus + 1} (${g.Pmax.toFixed(0)} MW)`,
        }));
      case "bus":
        return pc.bus.map((_, i) => ({ value: String(i), label: `Bus ${i + 1}` }));
      default:
        return [];
    }
  }, [catalog.targetType, lines, xfmrs, pc]);

  const apply = () => {
    if (kind === "storm") {
      onInduce(kind, [Number(stormK)]);
      return;
    }
    if (kind === "load_surge") {
      onInduce(kind, [], Number(surge));
      return;
    }
    if (kind === "total_blackout") {
      onInduce(kind, []);
      return;
    }
    onInduce(kind, [Number(target)]);
  };

  return (
    <div className="panel flex flex-col gap-3 p-4 animate-[rise_0.5s_var(--ease-smooth)_both]">
      <div>
        <p className="label-eyebrow">Disturbance composer</p>
        <h3 className="mt-1 text-sm font-semibold tracking-tight">Induce a contingency</h3>
      </div>

      <Select
        value={kind}
        onValueChange={(v) => {
          setKind(v as FaultKind);
          setTarget("0");
        }}
        disabled={disabled}
      >
        <SelectTrigger>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {FAULT_CATALOG.map((f) => (
            <SelectItem key={f.kind} value={f.kind}>
              {f.title}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <p className="text-xs text-muted-foreground leading-relaxed">{catalog.description}</p>

      {catalog.targetType !== "none" && targetOptions.length > 0 && (
        <Select value={target} onValueChange={setTarget} disabled={disabled}>
          <SelectTrigger>
            <SelectValue placeholder="Select target" />
          </SelectTrigger>
          <SelectContent className="max-h-64">
            {targetOptions.map((o) => (
              <SelectItem key={o.value} value={o.value}>
                {o.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}

      {kind === "storm" && (
        <label className="flex items-center justify-between gap-3 text-xs">
          <span className="text-muted-foreground">Branches lost (k)</span>
          <input
            type="number"
            min={1}
            max={pc.branch.length}
            value={stormK}
            onChange={(e) => setStormK(e.target.value)}
            className="num h-8 w-20 rounded-md border border-input bg-background px-2"
            disabled={disabled}
          />
        </label>
      )}

      {kind === "load_surge" && (
        <label className="flex items-center justify-between gap-3 text-xs">
          <span className="text-muted-foreground">Demand multiplier</span>
          <input
            type="number"
            min={1.05}
            max={2}
            step={0.05}
            value={surge}
            onChange={(e) => setSurge(e.target.value)}
            className="num h-8 w-20 rounded-md border border-input bg-background px-2"
            disabled={disabled}
          />
        </label>
      )}

      <div className="flex flex-wrap gap-2 pt-1">
        <Button size="sm" onClick={apply} disabled={disabled} className="gap-1.5">
          <Zap className="size-3.5" />
          Apply fault
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={disabled}
          onClick={() => onInduce("total_blackout", [])}
          className="gap-1.5"
        >
          <CircleOff className="size-3.5" />
          Blackout
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={disabled}
          onClick={() => onInduce("storm", [Math.max(4, Math.round(pc.branch.length * 0.12))])}
          className="gap-1.5"
        >
          <CloudLightning className="size-3.5" />
          Storm
        </Button>
      </div>

      <div className="mt-1 flex items-start gap-2 rounded-md bg-signal-soft/60 px-2.5 py-2 text-[11px] leading-snug text-foreground/80">
        <Activity className="mt-0.5 size-3.5 shrink-0 text-signal" />
        Every fault and restoration action is validated with a full AC Newton–Raphson power flow.
      </div>
    </div>
  );
}
