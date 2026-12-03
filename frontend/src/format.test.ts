import { describe, expect, test } from "vitest";
import { attemptLines, budgetPercent, formatLatency, gateLabel, outcomeSentence, stageDisplay } from "./format";
import type { PipelineRun, StageRecord } from "./types";

function stage(overrides: Partial<StageRecord> = {}): StageRecord {
  return {
    stage: "planner", order: 1, status: "passed", input_contract: "p26.brief/v1", output_contract: "p26.plan/v1",
    input: null, output: null, gate: { passed: true, rules: ["schema", "topic"], violations: [] },
    attempts: [{ number: 1, outcome: "passed", category: null, retryable: false, latency_ms: 4, tokens: 10, violations: [] }],
    tokens: 10, latency_ms: 4, artifact_id: "planner-1", ...overrides,
  };
}

function run(overrides: Partial<PipelineRun> = {}): PipelineRun {
  return {
    id: "r1", tenant_id: "t", caller_id: "c", purpose: "purpose text", topic: "topic text", provider: "fixture",
    scenario: "happy", status: "succeeded", limits: {}, stages: [], artifacts: [], result: null, failure: null,
    total_tokens: 0, latency_ms: 0, trace_id: "", created_at: "", completed_at: null, audit: [], ...overrides,
  };
}

describe("latency and budget formatting", () => {
  test("keeps sub-second values in milliseconds and rounds larger ones to seconds", () => {
    expect(formatLatency(412.4)).toBe("412 ms");
    expect(formatLatency(2500)).toBe("2.50 s");
    expect(formatLatency(null)).toBe("not finished");
  });

  test("clamps the budget percentage between 0 and 100", () => {
    expect(budgetPercent(500, 1000)).toBe(50);
    expect(budgetPercent(5000, 1000)).toBe(100);
    expect(budgetPercent(10, 0)).toBe(0);
  });
});

describe("gate and attempt wording", () => {
  test("names the gate result and the violation count", () => {
    expect(gateLabel(stage())).toBe("Gate passed (2 rules)");
    const failed = stage({
      status: "gate_failed",
      gate: { passed: false, rules: ["schema"], violations: [{ code: "UNKNOWN_CITATION", message: "x" }] },
    });
    expect(gateLabel(failed)).toBe("Gate failed (1 violation)");
    expect(gateLabel(stage({ status: "not_run", gate: null }))).toBe("Not run");
  });

  test("describes a rate-limited attempt followed by a pass", () => {
    const lines = attemptLines(stage({
      attempts: [
        { number: 1, outcome: "provider_error", category: "rate_limit", retryable: true, latency_ms: 1, tokens: 0, violations: [] },
        { number: 2, outcome: "passed", category: null, retryable: false, latency_ms: 3, tokens: 9, violations: [] },
      ],
    }));
    expect(lines[0]).toBe("Attempt 1: rate_limit, retried");
    expect(lines[1]).toMatch(/^Attempt 2: passed the gate/);
  });

  test("lists gate codes for a failed attempt", () => {
    const lines = attemptLines(stage({
      attempts: [{ number: 1, outcome: "gate_failed", category: null, retryable: false, latency_ms: 1, tokens: 1,
        violations: [{ code: "UNKNOWN_CITATION", message: "m" }] }],
    }));
    expect(lines[0]).toBe("Attempt 1: gate failed (UNKNOWN_CITATION)");
  });
});

describe("pipeline animation steps", () => {
  test("a stage is pending before the step, running at it, and done after it", () => {
    const passed = stage();
    expect(stageDisplay(passed, 2, 1)).toBe("pending");
    expect(stageDisplay(passed, 1, 1)).toBe("running");
    expect(stageDisplay(passed, 0, 1)).toBe("done");
  });

  test("a stage that never ran is skipped once the animation reaches it", () => {
    const notRun = stage({ status: "not_run", gate: null, attempts: [] });
    expect(stageDisplay(notRun, 3, 3)).toBe("running");
    expect(stageDisplay(notRun, 3, 4)).toBe("skipped");
    expect(stageDisplay(undefined, 3, 4)).toBe("skipped");
  });
});

describe("outcome sentences", () => {
  test("states the verdict for each terminal status", () => {
    expect(outcomeSentence(run({ status: "succeeded" }))).toContain("approved");
    expect(outcomeSentence(run({ status: "unknown_outcome" }))).toContain("not success");
    expect(outcomeSentence(run({ status: "gate_failed", failure: { code: "STAGE_GATE_FAILED", message: "m", stage: "writer" } })))
      .toContain("Stopped at writer");
    expect(outcomeSentence(run({ status: "timed_out" }))).toContain("deadline");
  });
});
