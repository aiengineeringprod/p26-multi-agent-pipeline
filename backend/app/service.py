"""Pipeline service: authorisation, identity, capability gates, idempotency and metrics.

The orchestrator never sees a request it could not have accepted here. Order of checks:
role -> identity -> capability -> configuration -> capacity -> idempotency -> execution.
During saturation even a replay is refused with 429; the stored record is not touched.
"""
from __future__ import annotations  # defers annotations: a class in this module defines a method named list

import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from .agents import AGENTS
from .config import Settings
from .contracts import (
    CONTRACT_MODELS,
    ERROR_CODES,
    FAILURE_CODES,
    PIPELINE_CONTRACT_VERSION,
    DomainError,
    PipelineRun,
    Principal,
    RunRequest,
    ScenarioInfo,
    StageInfo,
    TaskBrief,
)
from .orchestrator import RunContext, run_pipeline
from .providers import ModelProvider
from .store import RunStore
from .telemetry import run_latency, runs, tracer

SCENARIOS: tuple[ScenarioInfo, ...] = (
    ScenarioInfo(
        name="happy",
        summary="All four stages pass their gates and the reviewer approves.",
        expected_status="succeeded",
    ),
    ScenarioInfo(
        name="rate_limited_once",
        summary="Planner is rate limited once; the bounded retry succeeds.",
        expected_status="succeeded",
    ),
    ScenarioInfo(
        name="timeout_once",
        summary="Researcher times out once; the retry succeeds within the deadline.",
        expected_status="succeeded",
    ),
    ScenarioInfo(
        name="researcher_bad_citation",
        summary="Researcher cites S9, which does not exist. The gate rejects it and repair succeeds.",
        expected_status="succeeded",
    ),
    ScenarioInfo(
        name="writer_schema_violation",
        summary="Writer omits a required field on every attempt. The gate stops the run.",
        expected_status="gate_failed",
    ),
    ScenarioInfo(
        name="review_requests_revision",
        summary="Reviewer returns a valid revise verdict. The run ends as needs_revision.",
        expected_status="needs_revision",
    ),
    ScenarioInfo(
        name="unknown_outcome",
        summary="Writer call is sent with no confirmed reply. Recorded as unknown, never retried.",
        expected_status="unknown_outcome",
    ),
    ScenarioInfo(
        name="deadline_exceeded",
        summary="Reviewer runs past the run deadline. The stage is cancelled and the run times out.",
        expected_status="timed_out",
    ),
)
SCENARIO_NAMES = {scenario.name for scenario in SCENARIOS}

STAGE_PURPOSES = {agent.name: agent.purpose for agent in AGENTS}


class PipelineService:
    def __init__(self, store: RunStore, providers: dict[str, ModelProvider], settings: Settings):
        self.store = store
        self.providers = providers
        self.settings = settings
        self.active = 0

    async def submit(self, body: RunRequest, principal: Principal, idempotency_key: str) -> tuple[PipelineRun, bool]:
        if principal.role == "viewer":
            raise DomainError(403, "AUTHORIZATION_DENIED", "Viewer credentials can read runs, not create them")
        if body.tenant_id != principal.tenant_id or body.caller_id != principal.caller_id:
            raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")
        provider = self.providers[body.provider]
        if body.scenario != "happy" and "fault_injection" not in provider.capabilities:
            raise DomainError(422, "CAPABILITY_UNSUPPORTED", "This provider cannot inject the requested scenario")
        if not provider.configured:
            raise DomainError(503, "PROVIDER_NOT_CONFIGURED", "The provider is not configured in this deployment")

        fingerprint = body.fingerprint()
        run = PipelineRun(
            id=uuid4(),
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            idempotency_key=idempotency_key,
            fingerprint=fingerprint,
            purpose=body.purpose,
            topic=body.topic,
            provider=body.provider,
            scenario=body.scenario,
            status="in_progress",
            limits={
                "deadline_ms": body.deadline_ms,
                "max_stage_attempts": body.max_stage_attempts,
                "token_budget": body.token_budget,
            },
            created_at=datetime.now(UTC),
        )
        if self.active >= self.settings.max_active_runs:
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry later.")
        stored, created = await self.store.begin(run)
        if not created:
            if stored.fingerprint != fingerprint:
                raise DomainError(
                    409,
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency-Key was reused with a different payload",
                )
            return self.reconcile(stored), False
        self.active += 1
        started = time.monotonic()
        try:
            with tracer.start_as_current_span("pipeline.run") as span:
                run.trace_id = f"{span.get_span_context().trace_id:032x}"
                ctx = RunContext(
                    run=run,
                    brief=TaskBrief(topic=body.topic, purpose=body.purpose),
                    provider=provider,
                    scenario=body.scenario,
                    deadline_at=started + body.deadline_ms / 1000,
                    max_attempts=body.max_stage_attempts,
                    token_budget=body.token_budget,
                    backoff_base=self.settings.backoff_base_seconds,
                    backoff_cap=self.settings.backoff_cap_seconds,
                )
                await run_pipeline(ctx)
        finally:
            self.active -= 1
        await self.store.finish(run)
        runs.labels(provider=body.provider, status=run.status).inc()
        run_latency.labels(provider=body.provider).observe(time.monotonic() - started)
        return run, True

    def reconcile(self, run: PipelineRun) -> PipelineRun:
        """A run still in progress past the stale window lost its executor. Report it as unknown."""
        if run.status != "in_progress":
            return run
        if datetime.now(UTC) - run.created_at < timedelta(seconds=self.settings.stale_after_seconds):
            return run
        run.status = "unknown_outcome"
        run.failure = None
        return run

    async def get(self, run_id: UUID, principal: Principal) -> PipelineRun:
        return self.reconcile(await self.store.get(run_id, principal.tenant_id))

    async def list(self, principal: Principal) -> list[PipelineRun]:
        return [self.reconcile(run) for run in await self.store.list(principal.tenant_id)]


def contracts_document() -> dict[str, Any]:
    return {
        "version": PIPELINE_CONTRACT_VERSION,
        "handoffs": {name: model.model_json_schema() for name, model in CONTRACT_MODELS.items()},
        "stages": [
            StageInfo(
                stage=agent.name,
                order=agent.order,
                purpose=STAGE_PURPOSES[agent.name],
                input_contract=agent.input_contract,
                output_contract=agent.output_contract,
                gate_rules=list(agent.gate_rules),
            ).model_dump(mode="json")
            for agent in AGENTS
        ],
        "scenarios": [scenario.model_dump(mode="json") for scenario in SCENARIOS],
        "error_codes": {
            code: {"status": status, "meaning": meaning} for code, (status, meaning) in ERROR_CODES.items()
        },
        "failure_codes": FAILURE_CODES,
    }
