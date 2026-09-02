import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import type { RestorationStep } from "@/lib/powerflow/restoration";
import { cn } from "@/lib/utils";
import { Pause, Play, SkipBack, SkipForward } from "lucide-react";

interface TimelineScrubberProps {
  steps: RestorationStep[];
  stepIndex: number;
  playing: boolean;
  onStepChange: (i: number) => void;
  onPlayingChange: (p: boolean) => void;
  className?: string;
}

export function TimelineScrubber({
  steps,
  stepIndex,
  playing,
  onStepChange,
  onPlayingChange,
  className,
}: TimelineScrubberProps) {
  const step = steps[stepIndex];
  const max = Math.max(0, steps.length - 1);

  if (!steps.length) {
    return (
      <div className={cn("panel flex items-center justify-center p-4 text-sm text-muted-foreground", className)}>
        Run an auto-plan to unlock the restoration timeline.
      </div>
    );
  }

  return (
    <div className={cn("panel flex flex-col gap-3 p-4", className)}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="label-eyebrow">Restoration timeline</p>
          <h3 className="mt-0.5 text-sm font-semibold tracking-tight">
            Step {stepIndex + 1} / {steps.length}
            <span className="ml-2 font-normal text-muted-foreground">
              t = {step?.timeMin ?? 0} min
            </span>
          </h3>
          <p className="mt-1 max-w-xl text-xs text-muted-foreground leading-relaxed">
            <span className="font-medium text-foreground">{step?.action.label}</span>
            {step?.action.detail ? ` — ${step.action.detail}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <Button
            size="icon"
            variant="outline"
            onClick={() => onStepChange(Math.max(0, stepIndex - 1))}
            aria-label="Previous step"
          >
            <SkipBack className="size-4" />
          </Button>
          <Button
            size="icon"
            variant={playing ? "secondary" : "default"}
            onClick={() => onPlayingChange(!playing)}
            aria-label={playing ? "Pause" : "Play"}
          >
            {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
          </Button>
          <Button
            size="icon"
            variant="outline"
            onClick={() => onStepChange(Math.min(max, stepIndex + 1))}
            aria-label="Next step"
          >
            <SkipForward className="size-4" />
          </Button>
        </div>
      </div>

      <Slider
        value={[stepIndex]}
        min={0}
        max={max}
        step={1}
        onValueChange={(v) => {
          onPlayingChange(false);
          onStepChange(v[0] ?? 0);
        }}
      />

      <div className="flex justify-between text-[10px] text-muted-foreground font-mono">
        <span>post-fault</span>
        <span>
          served {step?.servedPct.toFixed(1)}% · energised {step?.energizedPct.toFixed(1)}%
        </span>
        <span>t = {steps[max]?.timeMin ?? 0} min</span>
      </div>
    </div>
  );
}
