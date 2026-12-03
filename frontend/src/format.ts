import type { Artifact, PipelineRun, StageRecord, StageStatus } from "./types";

/** Human-readable latency. Sub-second values stay in milliseconds for the teaching view. */
export function formatLatency(milliseconds: number | null): string {
  if (milliseconds === null || Number.isNaN(milliseconds)) return "not finished";
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  return `${(milliseconds / 1000).toFixed(2)} s`;
}

export function statusLabel(status: string): string {
  return status.replaceAll("_", " ");
}

/** Gate wording for the pipeline cards: pass, fail with count, or not evaluated. */
export function gateLabel(stage: StageRecord): string {
  if (!stage.gate) return stage.status === "not_run" ? "Not run" : "No gate result";
  if (stage.gate.passed) return `Gate passed (${stage.gate.rules.length} rules)`;
  const count = stage.gate.violations.length;
  return `Gate failed (${count} ${count === 1 ? "violation" : "violations"})`;
}

/** One line per attempt, e.g. "Attempt 1: rate_limit, retried" or "Attempt 2: passed". */
export function attemptLines(stage: StageRecord): string[] {
  return stage.attempts.map((attempt) => {
    if (attempt.outcome === "passed") return `Attempt ${attempt.number}: passed the gate in ${formatLatency(attempt.latency_ms)}`;
    if (attempt.outcome === "gate_failed") {
      const codes = attempt.violations.map((violation) => violation.code).join(", ");
      return `Attempt ${attempt.number}: gate failed (${codes || "no detail"})`;
    }
    const category = attempt.category ?? attempt.outcome;
    return `Attempt ${attempt.number}: ${category}${attempt.retryable ? ", retried" : ", not retried"}`;
  });
}

/** Display state of one stage while the pipeline animation replays the run. */
export type StageDisplay = "pending" | "running" | "done" | "skipped";

/**
 * `step` is how many stages the animation has reached. Stage `index` is running when step === index,
 * done when step > index, and pending otherwise. Stages that never ran are skipped once reached.
 */
export function stageDisplay(stage: StageRecord | undefined, index: number, step: number): StageDisplay {
  if (index > step) return "pending";
  if (index === step) return "running";
  if (!stage || stage.status === "not_run") return "skipped";
  return "done";
}

export function passedStageCount(run: PipelineRun | undefined): number {
  return run ? run.stages.filter((stage) => stage.status === "passed").length : 0;
}

export function outcomeSentence(run: PipelineRun): string {
  switch (run.status) {
    case "succeeded":
      return "All four stages passed their gates and the reviewer approved the draft.";
    case "needs_revision":
      return "The reviewer returned a valid revise verdict. The draft is kept for a human to act on.";
    case "gate_failed":
      return `Stopped at ${run.failure?.stage ?? "a stage"}: its output failed the validation gate on every allowed attempt. Later stages did not run.`;
    case "timed_out":
      return "The run deadline ended before a stage finished. The stage was cancelled.";
    case "unknown_outcome":
      return "A provider call has no confirmed reply. It is recorded as unknown, not success, and is not retried.";
    case "failed":
      return `Stopped: ${run.failure?.code ?? "unknown"}. No further stage ran.`;
    default:
      return "Still running under its deadline.";
  }
}

export function budgetPercent(tokens: number, budget: number): number {
  if (budget <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((tokens / budget) * 100)));
}

export function artifactShort(artifact: Artifact): string {
  return `${artifact.sha256.slice(0, 12)}…`;
}

export function statusTone(status: StageStatus): "good" | "bad" | "muted" | "warn" {
  if (status === "passed") return "good";
  if (status === "not_run") return "muted";
  if (status === "unknown_outcome" || status === "timed_out") return "warn";
  return "bad";
}
