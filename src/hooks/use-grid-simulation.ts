import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import {
  CASE_LIST,
  CASES,
  defaultBlackStart,
  type CaseId,
} from "@/lib/powerflow/cases";
import {
  applyFault,
  cloneState,
  describeFault,
  randomStormTargets,
  type FaultEvent,
  type FaultKind,
} from "@/lib/powerflow/faults";
import {
  DEFAULT_PLAN_OPTIONS,
  planRestoration,
  prepareRestorationStart,
  type PlanResult,
  type RestorationStep,
} from "@/lib/powerflow/restoration";
import { makeInitialState, solvePowerFlow } from "@/lib/powerflow/solver";
import type { GridState, PowerCase, SolveResult } from "@/lib/powerflow/types";

export type Phase = "intact" | "faulted" | "planning" | "planned";

export interface SimulationSnapshot {
  state: GridState;
  result: SolveResult;
  label: string;
  timeMin: number;
  servedPct: number;
  energizedPct: number;
}

function snapshotFrom(
  state: GridState,
  result: SolveResult,
  label: string,
  timeMin = 0,
): SimulationSnapshot {
  const servedPct = result.totalLoad > 0 ? (result.servedLoad / result.totalLoad) * 100 : 100;
  const energizedPct =
    (result.energized.filter(Boolean).length / result.energized.length) * 100;
  return { state, result, label, timeMin, servedPct, energizedPct };
}

function uid() {
  return `f-${Math.random().toString(36).slice(2, 9)}`;
}

export function useGridSimulation(initialCase: CaseId = "case57") {
  const [caseId, setCaseId] = useState<CaseId>(initialCase);
  const pc = CASES[caseId] as PowerCase;

  const [phase, setPhase] = useState<Phase>("intact");
  const [baseState, setBaseState] = useState<GridState>(() => makeInitialState(pc));
  const [faultedState, setFaultedState] = useState<GridState | null>(null);
  const [activeFault, setActiveFault] = useState<FaultEvent | null>(null);
  const [blackStart, setBlackStart] = useState<number[]>(() => defaultBlackStart(pc));
  const [plan, setPlan] = useState<PlanResult | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [planProgress, setPlanProgress] = useState(0);
  const [planNote, setPlanNote] = useState("");
  const [manualMode, setManualMode] = useState(false);
  const [manualState, setManualState] = useState<GridState | null>(null);
  const playRef = useRef<number | null>(null);

  const resetCase = useCallback((id: CaseId) => {
    const next = CASES[id] as PowerCase;
    const s = makeInitialState(next);
    setCaseId(id);
    setBaseState(s);
    setFaultedState(null);
    setActiveFault(null);
    setBlackStart(defaultBlackStart(next));
    setPlan(null);
    setStepIndex(0);
    setPlaying(false);
    setPhase("intact");
    setManualMode(false);
    setManualState(null);
    setPlanProgress(0);
    setPlanNote("");
  }, []);

  const intactResult = useMemo(
    () => solvePowerFlow(pc, baseState, { enforceQLimits: true }),
    [pc, baseState],
  );

  const current: SimulationSnapshot = useMemo(() => {
    if (manualMode && manualState) {
      const r = solvePowerFlow(pc, manualState, { enforceQLimits: true });
      return snapshotFrom(manualState, r, "Manual switching");
    }
    if (phase === "planned" && plan && plan.steps.length) {
      const step = plan.steps[Math.min(stepIndex, plan.steps.length - 1)]!;
      return snapshotFrom(
        step.state,
        step.result,
        step.action.label,
        step.timeMin,
      );
    }
    if ((phase === "faulted" || phase === "planning") && faultedState) {
      const r = solvePowerFlow(pc, faultedState, { enforceQLimits: true });
      return snapshotFrom(
        faultedState,
        r,
        activeFault ? describeFault(pc, activeFault) : "Post-disturbance",
      );
    }
    return snapshotFrom(baseState, intactResult, "Intact base case");
  }, [
    manualMode,
    manualState,
    phase,
    plan,
    stepIndex,
    faultedState,
    activeFault,
    baseState,
    intactResult,
    pc,
  ]);

  const chartSeries = useMemo(() => {
    if (!plan?.steps.length) {
      return [
        {
          step: 0,
          timeMin: 0,
          served: current.servedPct,
          energized: current.energizedPct,
          vmin: Math.min(...current.result.vm.filter((_, i) => current.result.energized[i]), 1),
          vmax: Math.max(...current.result.vm.filter((_, i) => current.result.energized[i]), 1),
          label: current.label,
        },
      ];
    }
    return plan.steps.map((s) => {
      const liveVm = s.result.vm.filter((_, i) => s.result.energized[i]);
      return {
        step: s.index,
        timeMin: s.timeMin,
        served: s.servedPct,
        energized: s.energizedPct,
        vmin: liveVm.length ? Math.min(...liveVm) : 0,
        vmax: liveVm.length ? Math.max(...liveVm) : 0,
        label: s.action.label,
      };
    });
  }, [plan, current]);

  const induceFault = useCallback(
    (kind: FaultKind, targets: number[], magnitude?: number) => {
      const event: FaultEvent = {
        id: uid(),
        kind,
        targets:
          kind === "storm"
            ? randomStormTargets(pc, targets[0] ?? 8)
            : targets,
        label: kind,
        ...(magnitude !== undefined ? { magnitude } : {}),
      };
      if (kind === "storm") {
        event.label = `Storm N-${event.targets.length}`;
      }
      const next = applyFault(pc, makeInitialState(pc), event);
      setBaseState(makeInitialState(pc));
      setFaultedState(next);
      setActiveFault(event);
      setPlan(null);
      setStepIndex(0);
      setPlaying(false);
      setManualMode(false);
      setManualState(null);
      setPhase("faulted");
      toast.message("Disturbance applied", { description: describeFault(pc, event) });
    },
    [pc],
  );

  const runAutoPlan = useCallback(async () => {
    if (!faultedState) {
      toast.error("Induce a disturbance first");
      return;
    }
    setPlaying(false);
    setManualMode(false);
    setManualState(null);
    setPhase("planning");
    setPlanProgress(0);
    setPlanNote("Preparing…");
    try {
      const prepared = prepareRestorationStart(pc, faultedState);
      const result = await planRestoration(
        pc,
        prepared,
        { ...DEFAULT_PLAN_OPTIONS, blackStart, enforceQLimits: true },
        (pct, note) => {
          setPlanProgress(pct);
          setPlanNote(note);
        },
      );
      setPlan(result);
      setStepIndex(0);
      setPhase("planned");
      toast.success("Restoration plan ready", {
        description: `${result.steps.length} steps · ${result.finalServedPct.toFixed(1)}% load served`,
      });
    } catch (err) {
      console.error(err);
      setPhase("faulted");
      toast.error("Planning failed", {
        description: err instanceof Error ? err.message : "Unknown error",
      });
    }
  }, [faultedState, pc, blackStart]);

  const resetIntact = useCallback(() => {
    resetCase(caseId);
    toast.message("Reset to intact network");
  }, [caseId, resetCase]);

  const enterManual = useCallback(() => {
    const seed =
      faultedState ??
      (plan?.steps[stepIndex]?.state ? cloneState(plan.steps[stepIndex]!.state) : null) ??
      cloneState(baseState);
    setManualState(seed);
    setManualMode(true);
    setPlaying(false);
    toast.message("Manual switching", {
      description: "Click open branches to close, generators to start, dead loads to pick up.",
    });
  }, [faultedState, plan, stepIndex, baseState]);

  const exitManual = useCallback(() => {
    setManualMode(false);
    setManualState(null);
  }, []);

  const toggleBranch = useCallback(
    (branchIdx: number) => {
      if (!manualMode || !manualState) return;
      const next = cloneState(manualState);
      next.branchClosed[branchIdx] = !next.branchClosed[branchIdx];
      if (next.branchClosed[branchIdx]) {
        const br = pc.branch[branchIdx]!;
        const r0 = solvePowerFlow(pc, manualState, {});
        if (!r0.energized[br.f] && !r0.energized[br.t]) {
          toast.error("Cannot energise — neither end is live");
          return;
        }
        const dark = r0.energized[br.f] ? br.t : br.f;
        if (!r0.energized[dark]) next.loadScale[dark] = 0;
      }
      const r = solvePowerFlow(pc, next, { enforceQLimits: true });
      if (!r.converged) {
        toast.error("Power flow did not converge — action rejected");
        return;
      }
      setManualState(next);
    },
    [manualMode, manualState, pc],
  );

  const toggleGen = useCallback(
    (genIdx: number) => {
      if (!manualMode || !manualState) return;
      const next = cloneState(manualState);
      const goingOnline = !next.genOnline[genIdx];
      next.genOnline[genIdx] = goingOnline;
      next.genP[genIdx] = goingOnline ? 0 : 0;
      const r = solvePowerFlow(pc, next, { enforceQLimits: true });
      if (!r.converged && goingOnline) {
        toast.error("Unit start rejected — non-convergent state");
        return;
      }
      setManualState(next);
      toast.message(
        goingOnline
          ? `Started unit at bus ${pc.gen[genIdx]!.bus + 1}`
          : `Tripped unit at bus ${pc.gen[genIdx]!.bus + 1}`,
      );
    },
    [manualMode, manualState, pc],
  );

  const pickupLoad = useCallback(
    (busIdx: number, frac = 0.25) => {
      if (!manualMode || !manualState) return;
      const next = cloneState(manualState);
      const r0 = solvePowerFlow(pc, manualState, {});
      if (!r0.energized[busIdx]) {
        toast.error("Bus is de-energised");
        return;
      }
      next.loadScale[busIdx] = Math.min(1, next.loadScale[busIdx] + frac);
      const r = solvePowerFlow(pc, next, { enforceQLimits: true });
      if (!r.converged) {
        toast.error("Load pickup rejected");
        return;
      }
      setManualState(next);
    },
    [manualMode, manualState, pc],
  );

  // Playback
  useEffect(() => {
    if (!playing || !plan?.steps.length) return;
    playRef.current = window.setInterval(() => {
      setStepIndex((i) => {
        if (i >= plan.steps.length - 1) {
          setPlaying(false);
          return i;
        }
        return i + 1;
      });
    }, 650);
    return () => {
      if (playRef.current) window.clearInterval(playRef.current);
    };
  }, [playing, plan]);

  const steps: RestorationStep[] = plan?.steps ?? [];

  return {
    caseId,
    caseMeta: CASE_LIST.find((c) => c.id === caseId)!,
    cases: CASE_LIST,
    pc,
    phase,
    current,
    chartSeries,
    activeFault,
    blackStart,
    setBlackStart,
    plan,
    steps,
    stepIndex,
    setStepIndex,
    playing,
    setPlaying,
    planProgress,
    planNote,
    manualMode,
    resetCase,
    resetIntact,
    induceFault,
    runAutoPlan,
    enterManual,
    exitManual,
    toggleBranch,
    toggleGen,
    pickupLoad,
  };
}
