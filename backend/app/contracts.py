"""Versioned handoff contracts, run records and the error envelope for the multi-agent pipeline.

Every stage consumes one typed contract and produces another. Each contract carries a literal
`contract` field so a payload from the wrong version is rejected at the handoff, not later.
All models forbid extra fields: a stage cannot smuggle data past its contract.
"""

import hashlib
import json
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

PIPELINE_CONTRACT_VERSION = "p26.pipeline/v1"

StageName = Literal["planner", "researcher", "writer", "reviewer"]
Provider = Literal["fixture", "azure_openai"]
Role = Literal["viewer", "engineer", "operator"]
Scenario = Literal[
    "happy",
    "rate_limited_once",
    "timeout_once",
    "researcher_bad_citation",
    "writer_schema_violation",
    "review_requests_revision",
    "unknown_outcome",
    "deadline_exceeded",
]
RunStatus = Literal[
    "in_progress",
    "succeeded",
    "needs_revision",
    "gate_failed",
    "failed",
    "timed_out",
    "unknown_outcome",
]
StageStatus = Literal["passed", "gate_failed", "failed", "timed_out", "unknown_outcome", "not_run"]
AttemptOutcome = Literal["passed", "gate_failed", "provider_error", "timed_out", "unknown_outcome"]
Capability = Literal["fault_injection", "structured_output"]

# Stable public error codes -> (HTTP status, meaning). Used by the envelope and /api/v1/contracts.
ERROR_CODES: dict[str, tuple[int, str]] = {
    "AUTHENTICATION_REQUIRED": (401, "X-API-Key is missing or unknown."),
    "AUTHORIZATION_DENIED": (403, "The role on this credential cannot perform the action."),
    "IDENTITY_MISMATCH": (403, "Tenant or caller in the body does not match the credential."),
    "OPERATOR_REQUIRED": (403, "This operation needs an operator credential."),
    "VALIDATION_FAILED": (422, "Request failed schema or bounds checks. Input is not echoed."),
    "CAPABILITY_UNSUPPORTED": (
        422,
        "The provider lacks a feature the scenario needs. No call made.",
    ),
    "PROVIDER_NOT_CONFIGURED": (503, "The provider is not configured in this deployment."),
    "IDEMPOTENCY_CONFLICT": (409, "Idempotency-Key was reused with a different payload."),
    "CAPACITY_EXHAUSTED": (429, "Too many runs are active. Retry later."),
    "RUN_NOT_FOUND": (404, "No run with that id exists in this tenant."),
    "MODULE_NOT_FOUND": (404, "That source module is not on the learning allowlist."),
    "DATABASE_UNAVAILABLE": (503, "The database is not ready."),
    "INTERNAL_FAILURE": (500, "Unexpected failure. Use the request_id to find the server log."),
}

# Run-level failure codes recorded in PipelineRun.failure (not HTTP errors).
FAILURE_CODES: dict[str, str] = {
    "STAGE_GATE_FAILED": "A stage output failed its validation gate on every allowed attempt.",
    "HANDOFF_CONTRACT_VIOLATION": "A stage received an artifact that does not match its input contract.",
    "PROVIDER_FAILED": "A retryable provider error persisted past the attempt limit.",
    "DEADLINE_EXCEEDED": "The run deadline ended before the stage completed.",
    "TOKEN_BUDGET_EXCEEDED": "The next stage call could not be covered by the token budget.",
    "UNKNOWN_REMOTE_OUTCOME": "A provider call was sent with no confirmed reply. Not retried.",
}


SourceId = Annotated[str, StringConstraints(pattern=r"^S[1-9][0-9]?$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, validate_assignment=True)


class RunRequest(Contract):
    tenant_id: str = Field(min_length=1, max_length=80, description="Must match the credential.")
    caller_id: str = Field(min_length=1, max_length=80, description="Must match the credential.")
    purpose: str = Field(min_length=5, max_length=200, description="Why this run is requested.")
    topic: str = Field(min_length=3, max_length=160, description="The research brief topic.")
    provider: Provider = Field(default="fixture", description="Fixture is offline and deterministic.")
    scenario: Scenario = Field(default="happy", description="Fixture-only fault injection.")
    deadline_ms: int = Field(default=30000, ge=100, le=120000, description="Whole-run deadline.")
    max_stage_attempts: int = Field(default=2, ge=1, le=3, description="Attempts per stage.")
    token_budget: int = Field(default=20000, ge=1000, le=200000, description="Tokens for all stages.")

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "learning-lab",
                    "caller_id": "local-engineer",
                    "purpose": "Brief a team on multi-agent handoffs",
                    "topic": "Multi-agent handoff contracts",
                    "provider": "fixture",
                    "scenario": "researcher_bad_citation",
                    "deadline_ms": 30000,
                    "max_stage_attempts": 2,
                    "token_budget": 20000,
                }
            ]
        },
    )

    def fingerprint(self) -> str:
        payload = self.model_dump(mode="json")
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class Principal(Contract):
    tenant_id: str = Field(min_length=1, max_length=80)
    caller_id: str = Field(min_length=1, max_length=80)
    role: Role = "engineer"


# ---- Handoff contracts: one per stage boundary ---------------------------------------------------


class TaskBrief(Contract):
    """Input to the planner. Built from the run request by the orchestrator."""

    contract: Literal["p26.brief/v1"] = "p26.brief/v1"
    topic: str = Field(min_length=3, max_length=160)
    purpose: str = Field(min_length=5, max_length=200)


class PlanHandoff(Contract):
    """Planner output, input to the researcher."""

    contract: Literal["p26.plan/v1"] = "p26.plan/v1"
    topic: str = Field(min_length=3, max_length=160)
    questions: list[str] = Field(min_length=2, max_length=5)
    success_criteria: list[str] = Field(min_length=1, max_length=5)


class Source(Contract):
    id: SourceId
    title: str = Field(min_length=3, max_length=120)
    excerpt: str = Field(min_length=10, max_length=400)


class Finding(Contract):
    question_index: int = Field(ge=0, le=4)
    claim: str = Field(min_length=5, max_length=300)
    source_ids: list[SourceId] = Field(min_length=1, max_length=4)


class ResearchHandoff(Contract):
    """Researcher output, input to the writer. Sources come only from the fixture corpus."""

    contract: Literal["p26.research/v1"] = "p26.research/v1"
    topic: str = Field(min_length=3, max_length=160)
    sources: list[Source] = Field(min_length=2, max_length=6)
    findings: list[Finding] = Field(min_length=2, max_length=8)


class Section(Contract):
    heading: str = Field(min_length=3, max_length=80)
    body: str = Field(min_length=10, max_length=800)
    citations: list[SourceId] = Field(min_length=1, max_length=4)


class DraftHandoff(Contract):
    """Writer output, input to the reviewer."""

    contract: Literal["p26.draft/v1"] = "p26.draft/v1"
    title: str = Field(min_length=5, max_length=120)
    sections: list[Section] = Field(min_length=2, max_length=5)


class ReviewInput(Contract):
    """Reviewer input: the draft plus the research it must be grounded in."""

    draft: DraftHandoff
    research: ResearchHandoff


class ReviewCheck(Contract):
    name: str = Field(min_length=3, max_length=60)
    passed: bool
    detail: str = Field(min_length=3, max_length=200)


class ReviewHandoff(Contract):
    """Reviewer output: the final verdict for the run."""

    contract: Literal["p26.review/v1"] = "p26.review/v1"
    verdict: Literal["approve", "revise"]
    checks: list[ReviewCheck] = Field(min_length=3, max_length=8)
    issues: list[str] = Field(default_factory=list, max_length=8)


# ---- Run records ---------------------------------------------------------------------------------


class GateViolation(Contract):
    code: str = Field(min_length=3, max_length=60)
    message: str = Field(max_length=300)


class GateResult(Contract):
    passed: bool
    rules: list[str] = Field(default_factory=list)
    violations: list[GateViolation] = Field(default_factory=list)


class StageAttempt(Contract):
    number: int = Field(ge=1)
    outcome: AttemptOutcome
    category: str | None = None
    retryable: bool = False
    latency_ms: float = 0.0
    tokens: int = 0
    violations: list[GateViolation] = Field(default_factory=list)


class StageRecord(Contract):
    stage: StageName
    order: int
    status: StageStatus
    input_contract: str
    output_contract: str
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    gate: GateResult | None = None
    attempts: list[StageAttempt] = Field(default_factory=list)
    tokens: int = 0
    latency_ms: float = 0.0
    artifact_id: str | None = None


class Artifact(Contract):
    id: str
    stage: StageName
    contract: str
    sha256: str
    size_bytes: int
    summary: str


class ErrorInfo(Contract):
    code: str
    message: str
    stage: StageName | None = None


class AuditEvent(Contract):
    at: datetime
    action: str
    actor: str
    resource: str
    outcome: str


class PipelineRun(Contract):
    id: UUID
    contracts_version: str = PIPELINE_CONTRACT_VERSION
    tenant_id: str
    caller_id: str
    idempotency_key: str
    fingerprint: str
    purpose: str
    topic: str
    provider: Provider
    scenario: Scenario
    status: RunStatus
    limits: dict[str, int]
    stages: list[StageRecord] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    failure: ErrorInfo | None = None
    total_tokens: int = 0
    latency_ms: float | None = None
    trace_id: str = ""
    created_at: datetime
    completed_at: datetime | None = None
    audit: list[AuditEvent] = Field(default_factory=list)


class StageInfo(Contract):
    stage: StageName
    order: int
    purpose: str
    input_contract: str
    output_contract: str
    gate_rules: list[str]


class ScenarioInfo(Contract):
    name: Scenario
    summary: str
    expected_status: RunStatus


class ErrorBody(Contract):
    code: str
    message: str


class ErrorResponse(Contract):
    error: ErrorBody
    request_id: str


CONTRACT_MODELS: dict[str, type[Contract]] = {
    "p26.brief/v1": TaskBrief,
    "p26.plan/v1": PlanHandoff,
    "p26.research/v1": ResearchHandoff,
    "p26.draft/v1": DraftHandoff,
    "p26.review/v1": ReviewHandoff,
}


class DomainError(Exception):
    """A gateway-level rejection rendered as the standard error envelope."""

    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message
        super().__init__(message)
