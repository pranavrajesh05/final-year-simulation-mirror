import { CASES, defaultBlackStart } from "../src/lib/powerflow/cases.ts";
import { makeInitialState, solvePowerFlow } from "../src/lib/powerflow/solver.ts";
import { applyFault } from "../src/lib/powerflow/faults.ts";
import { planRestoration, DEFAULT_PLAN_OPTIONS } from "../src/lib/powerflow/restoration.ts";

async function main() {
  const pc = CASES.case14;
  const base = makeInitialState(pc);
  const r0 = solvePowerFlow(pc, base, { enforceQLimits: true });
  const live = r0.vm.filter((_, i) => r0.energized[i]);
  console.log(
    "base converged",
    r0.converged,
    "served",
    ((r0.servedLoad / r0.totalLoad) * 100).toFixed(1) + "%",
    "vmin",
    Math.min(...live).toFixed(4),
  );

  const faulted = applyFault(pc, base, {
    id: "x",
    kind: "total_blackout",
    targets: [],
    label: "bo",
  });
  const plan = await planRestoration(pc, faulted, {
    ...DEFAULT_PLAN_OPTIONS,
    blackStart: defaultBlackStart(pc),
  });
  console.log(
    "plan steps",
    plan.steps.length,
    "final served",
    plan.finalServedPct.toFixed(1) + "%",
    "time",
    plan.totalTimeMin,
  );
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
