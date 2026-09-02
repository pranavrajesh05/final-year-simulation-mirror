import { createFileRoute } from "@tanstack/react-router";
import { useDeferredValue, useMemo } from "react";
import {
  Hand,
  Loader2,
  RotateCcw,
  Sparkles,
  Workflow,
} from "lucide-react";

import { FaultComposer } from "@/components/sim/FaultComposer";
import { NetworkCanvas } from "@/components/sim/NetworkCanvas";
import { RecoveryCharts } from "@/components/sim/RecoveryCharts";
import { TimelineScrubber } from "@/components/sim/TimelineScrubber";
import { ViolationsPanel } from "@/components/sim/ViolationsPanel";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useGridSimulation } from "@/hooks/use-grid-simulation";
import type { CaseId } from "@/lib/powerflow/cases";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  ssr: false,
  head: () => ({
    meta: [
      { title: "MARIA · Grid Restoration Simulator" },
      {
        name: "description",
        content:
          "AC power-flow validated black-start restoration on IEEE 14 / 30 / 57 / 118 bus systems.",
      },
    ],
  }),
  component: SimulatorPage,
});

function Kpi({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "default" | "live" | "warn" | "fault";
}) {
  return (
    <div className="panel flex min-w-0 flex-col gap-1 px-3.5 py-3">
      <p className="label-eyebrow">{label}</p>
      <p
        className={cn(
          "num text-xl font-semibold tracking-tight",
          tone === "live" && "text-live",
          tone === "warn" && "text-warn",
          tone === "fault" && "text-fault",
        )}
      >
        {value}
      </p>
      {hint ? <p className="truncate text-[11px] text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

function SimulatorPage() {
  const sim = useGridSimulation("case57");
  const deferredResult = useDeferredValue(sim.current.result);
  const deferredState = useDeferredValue(sim.current.state);

  const highlightBranches = useMemo(() => {
    if (!sim.activeFault) return [] as number[];
    if (
      sim.activeFault.kind === "line_trip" ||
      sim.activeFault.kind === "transformer_trip" ||
      sim.activeFault.kind === "storm"
    ) {
      return sim.activeFault.targets;
    }
    if (sim.activeFault.kind === "bus_fault") {
      const bus = sim.activeFault.targets[0];
      if (bus === undefined) return [];
      return sim.pc.branch
        .map((br, i) => (br.f === bus || br.t === bus ? i : -1))
        .filter((i) => i >= 0);
    }
    return [];
  }, [sim.activeFault, sim.pc]);

  const highlightBuses = useMemo(() => {
    if (!sim.activeFault) return [] as number[];
    if (sim.activeFault.kind === "bus_fault") return sim.activeFault.targets;
    if (sim.activeFault.kind === "generator_trip") {
      return sim.activeFault.targets.map((gi) => sim.pc.gen[gi]!.bus);
    }
    return [];
  }, [sim.activeFault, sim.pc]);

  const liveVm = deferredResult.vm.filter((_, i) => deferredResult.energized[i]);
  const vmin = liveVm.length ? Math.min(...liveVm) : 0;
  const vmax = liveVm.length ? Math.max(...liveVm) : 0;
  const maxLoad = Math.max(0, ...deferredResult.branches.map((b) => (b.energized ? b.loadingPct : 0)));

  const planning = sim.phase === "planning";

  return (
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top,_oklch(0.985_0.008_250)_0%,_oklch(1_0_0)_55%)]">
      <header className="border-b border-border/80 bg-background/80 backdrop-blur-sm">
        <div className="mx-auto flex max-w-[1480px] flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="min-w-0">
            <p className="label-eyebrow text-signal">MARIA · electrical layer</p>
            <h1 className="font-display text-xl font-semibold tracking-tight sm:text-2xl">
              Grid Restoration Simulator
            </h1>
            <p className="mt-0.5 max-w-2xl text-xs text-muted-foreground sm:text-sm">
              IEEE benchmark networks · AC Newton–Raphson power flow · black-start sequencing
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={sim.caseId}
              onValueChange={(v) => sim.resetCase(v as CaseId)}
              disabled={planning}
            >
              <SelectTrigger className="w-[160px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {sim.cases.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              variant="outline"
              size="sm"
              onClick={sim.resetIntact}
              disabled={planning}
              className="gap-1.5"
            >
              <RotateCcw className="size-3.5" />
              Reset
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-[1480px] gap-4 px-4 py-4 sm:px-6 lg:grid-cols-[300px_minmax(0,1fr)_280px]">
        {/* Left rail */}
        <aside className="flex flex-col gap-3">
          <div className="panel p-4">
            <p className="label-eyebrow">Case</p>
            <h2 className="mt-1 text-base font-semibold tracking-tight">{sim.caseMeta.label}</h2>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{sim.caseMeta.blurb}</p>
            <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-md bg-muted/70 px-1 py-2">
                <dt className="label-eyebrow">Buses</dt>
                <dd className="num text-sm font-semibold">{sim.pc.bus.length}</dd>
              </div>
              <div className="rounded-md bg-muted/70 px-1 py-2">
                <dt className="label-eyebrow">Branches</dt>
                <dd className="num text-sm font-semibold">{sim.pc.branch.length}</dd>
              </div>
              <div className="rounded-md bg-muted/70 px-1 py-2">
                <dt className="label-eyebrow">Units</dt>
                <dd className="num text-sm font-semibold">{sim.pc.gen.length}</dd>
              </div>
            </dl>
          </div>

          <FaultComposer pc={sim.pc} disabled={planning} onInduce={sim.induceFault} />

          <div className="panel flex flex-col gap-2.5 p-4">
            <p className="label-eyebrow">Restoration</p>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Black-start units:{" "}
              <span className="font-mono text-foreground">
                {sim.blackStart.map((i) => `G${i + 1}@${sim.pc.gen[i]!.bus + 1}`).join(", ") || "—"}
              </span>
            </p>
            <Button
              onClick={() => void sim.runAutoPlan()}
              disabled={planning || sim.phase === "intact"}
              className="gap-1.5"
            >
              {planning ? (
                <>
                  <Loader2 className="size-4 animate-spin" />
                  Planning {sim.planProgress.toFixed(0)}%
                </>
              ) : (
                <>
                  <Sparkles className="size-4" />
                  Auto-plan restoration
                </>
              )}
            </Button>
            {planning && (
              <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full bg-signal transition-all duration-300"
                  style={{ width: `${sim.planProgress}%` }}
                />
              </div>
            )}
            {planning && (
              <p className="text-[11px] text-muted-foreground font-mono">{sim.planNote}</p>
            )}

            <div className="flex gap-2">
              <Button
                variant={sim.manualMode ? "secondary" : "outline"}
                size="sm"
                className="flex-1 gap-1.5"
                disabled={planning}
                onClick={() => (sim.manualMode ? sim.exitManual() : sim.enterManual())}
              >
                <Hand className="size-3.5" />
                {sim.manualMode ? "Exit manual" : "Manual switch"}
              </Button>
            </div>
            {sim.manualMode && (
              <p className="text-[11px] leading-snug text-muted-foreground">
                Click open (dashed) branches to close, generator squares to start/trip, load buses
                to pick up 25% blocks. Invalid AC states are rejected.
              </p>
            )}
          </div>
        </aside>

        {/* Center */}
        <section className="flex min-w-0 flex-col gap-3">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Kpi
              label="Load served"
              value={`${sim.current.servedPct.toFixed(1)}%`}
              hint={`${deferredResult.servedLoad.toFixed(0)} / ${deferredResult.totalLoad.toFixed(0)} MW`}
              tone={sim.current.servedPct > 95 ? "live" : sim.current.servedPct > 40 ? "warn" : "fault"}
            />
            <Kpi
              label="Buses live"
              value={`${sim.current.energizedPct.toFixed(1)}%`}
              hint={`${deferredResult.energized.filter(Boolean).length} / ${sim.pc.bus.length}`}
              tone="live"
            />
            <Kpi
              label="Vmin / Vmax"
              value={`${vmin.toFixed(3)} · ${vmax.toFixed(3)}`}
              hint="per-unit on energised buses"
              tone={vmin < 0.94 || vmax > 1.06 ? "warn" : "default"}
            />
            <Kpi
              label="Max loading"
              value={`${maxLoad.toFixed(0)}%`}
              hint={deferredResult.converged ? "AC power flow OK" : "Did not converge"}
              tone={maxLoad > 100 ? "warn" : "default"}
            />
          </div>

          <div className="panel relative overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
              <div>
                <p className="label-eyebrow">Network canvas</p>
                <p className="text-xs text-muted-foreground">{sim.current.label}</p>
              </div>
              <div className="flex flex-wrap gap-3 text-[10px] font-mono text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  <i className="inline-block size-2 rounded-full bg-live" /> live
                </span>
                <span className="flex items-center gap-1.5">
                  <i className="inline-block size-2 rounded-full bg-dead" /> dead
                </span>
                <span className="flex items-center gap-1.5">
                  <i className="inline-block size-2 rounded-sm bg-live" /> gen
                </span>
                <span className="flex items-center gap-1.5">
                  <i className="inline-block size-2 rounded-full border border-fault bg-transparent" />{" "}
                  open / fault
                </span>
              </div>
            </div>
            <div className="relative h-[min(62vh,560px)] w-full bg-gradient-to-b from-white to-muted/30">
              <NetworkCanvas
                pc={sim.pc}
                result={deferredResult}
                branchClosed={deferredState.branchClosed}
                genOnline={deferredState.genOnline}
                highlightBranches={highlightBranches}
                highlightBuses={highlightBuses}
                interactive={sim.manualMode}
                onBranchClick={sim.toggleBranch}
                onGenClick={sim.toggleGen}
                onBusClick={(i) => sim.pickupLoad(i, 0.25)}
              />
              {planning && (
                <div className="absolute inset-0 flex items-center justify-center bg-background/55 backdrop-blur-[1px]">
                  <div className="panel flex items-center gap-3 px-4 py-3 text-sm shadow-float">
                    <Workflow className="size-5 animate-pulse text-signal" />
                    Sequencing restoration… validating each switch with AC power flow
                  </div>
                </div>
              )}
            </div>
          </div>

          <TimelineScrubber
            steps={sim.steps}
            stepIndex={sim.stepIndex}
            playing={sim.playing}
            onStepChange={sim.setStepIndex}
            onPlayingChange={sim.setPlaying}
          />

          <RecoveryCharts data={sim.chartSeries} activeStep={sim.stepIndex} />
        </section>

        {/* Right rail */}
        <aside className="flex flex-col gap-3">
          <ViolationsPanel
            violations={deferredResult.violations}
            converged={deferredResult.converged}
          />

          <div className="panel p-4">
            <p className="label-eyebrow">Islands</p>
            <h3 className="mt-0.5 text-sm font-semibold">Energised pockets</h3>
            <ul className="mt-2 max-h-40 space-y-1.5 overflow-y-auto">
              {deferredResult.islands.filter((isl) => isl.id >= 0 && isl.slack !== null).length ===
              0 ? (
                <li className="text-xs text-muted-foreground">No live islands</li>
              ) : (
                deferredResult.islands
                  .filter((isl) => isl.id >= 0 && isl.slack !== null)
                  .map((isl) => (
                    <li
                      key={`island-${isl.id}-${isl.buses[0] ?? 0}`}
                      className="rounded-md bg-muted/60 px-2.5 py-1.5 text-xs font-mono"
                    >
                      #{isl.id} · {isl.buses.length} buses · gen {isl.gen.toFixed(0)} MW · load{" "}
                      {isl.load.toFixed(0)} MW
                      {!isl.converged && <span className="ml-1 text-fault">· NC</span>}
                    </li>
                  ))
              )}
            </ul>
          </div>

          <div className="panel p-4">
            <p className="label-eyebrow">Plan summary</p>
            {sim.plan ? (
              <dl className="mt-2 space-y-2 text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Steps</dt>
                  <dd className="num font-medium">{sim.plan.steps.length}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Duration</dt>
                  <dd className="num font-medium">{sim.plan.totalTimeMin} min</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Final served</dt>
                  <dd className="num font-medium text-live">
                    {sim.plan.finalServedPct.toFixed(1)}%
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="mt-2 text-xs text-muted-foreground leading-relaxed">
                Induce a disturbance, then run the auto-plan. The sequencer cranks black-start
                units, energises outward, synchronises machines, and picks up cold load within
                reserve limits — rejecting any action that fails AC power flow.
              </p>
            )}
          </div>

          <div className="rounded-lg border border-dashed border-border bg-muted/30 px-3 py-3 text-[11px] leading-relaxed text-muted-foreground">
            Scenario transfer note: IEEE cases are electrical benchmarks. Real disaster recovery
            profiles (e.g. Hurricane Maria / Black Marble) calibrate severity — they do not map
            one-to-one onto bus numbers.
          </div>
        </aside>
      </main>
    </div>
  );
}
