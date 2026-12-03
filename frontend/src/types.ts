export type StageName = "planner" | "researcher" | "writer" | "reviewer";
export type RunStatus =
  | "in_progress" | "succeeded" | "needs_revision" | "gate_failed" | "failed" | "timed_out" | "unknown_outcome";
export type StageStatus = "passed" | "gate_failed" | "failed" | "timed_out" | "unknown_outcome" | "not_run";
export type Scenario =
  | "happy" | "rate_limited_once" | "timeout_once" | "researcher_bad_citation" | "writer_schema_violation"
  | "review_requests_revision" | "unknown_outcome" | "deadline_exceeded";
export type Provider = "fixture" | "azure_openai";
export type Role = "viewer" | "engineer" | "operator";

export interface Session { tenant_id: string; caller_id: string; role: Role }

export interface Violation { code: string; message: string }

export interface GateResult { passed: boolean; rules: string[]; violations: Violation[] }

export interface Attempt {
  number: number;
  outcome: string;
  category: string | null;
  retryable: boolean;
  latency_ms: number;
  tokens: number;
  violations: Violation[];
}

export interface StageRecord {
  stage: StageName;
  order: number;
  status: StageStatus;
  input_contract: string;
  output_contract: string;
  input: Record<string, unknown> | null;
  output: Record<string, unknown> | null;
  gate: GateResult | null;
  attempts: Attempt[];
  tokens: number;
  latency_ms: number;
  artifact_id: string | null;
}

export interface Artifact { id: string; stage: StageName; contract: string; sha256: string; size_bytes: number; summary: string }

export interface AuditEvent { at: string; action: string; actor: string; resource: string; outcome: string }

export interface Failure { code: string; message: string; stage: StageName | null }

export interface Draft {
  title: string;
  sections: { heading: string; body: string; citations: string[] }[];
}

export interface Review {
  verdict: "approve" | "revise";
  checks: { name: string; passed: boolean; detail: string }[];
  issues: string[];
}

export interface PipelineRun {
  id: string;
  tenant_id: string;
  caller_id: string;
  purpose: string;
  topic: string;
  provider: Provider;
  scenario: Scenario;
  status: RunStatus;
  limits: Record<string, number>;
  stages: StageRecord[];
  artifacts: Artifact[];
  result: { draft: Draft; review: Review | null } | null;
  failure: Failure | null;
  total_tokens: number;
  latency_ms: number | null;
  trace_id: string;
  created_at: string;
  completed_at: string | null;
  audit: AuditEvent[];
}

export interface ScenarioInfo { name: Scenario; summary: string; expected_status: RunStatus }

export interface StageInfo {
  stage: StageName;
  order: number;
  purpose: string;
  input_contract: string;
  output_contract: string;
  gate_rules: string[];
}

export interface ContractsDocument {
  version: string;
  handoffs: Record<string, unknown>;
  stages: StageInfo[];
  scenarios: ScenarioInfo[];
  error_codes: Record<string, { status: number; meaning: string }>;
  failure_codes: Record<string, string>;
}

export interface ApiOperation { path: string; method: string; summary: string }
