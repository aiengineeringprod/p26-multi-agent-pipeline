"""LangGraph orchestration of the four-stage pipeline.

The graph is a straight line: intake -> planner -> researcher -> writer -> reviewer -> finalize.
Each stage node runs `run_stage`, which owns the handoff check, the bounded attempt loop, the
deadline, the token budget and the validation gate. A stage that cannot pass sets `halt`, and the
conditional edge routes straight to finalize, so later stages are recorded as not_run.

Per-stage retry policy: retryable provider errors are retried with exponential backoff, capped
and bounded by the run deadline. Gate failures are retried with repair notes. Timeouts, unknown
remote outcomes and budget refusals are terminal, because repeating them could duplicate work.
"""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from .agents import AGENTS
from .agents.base import Agent
from .contracts import (
    Artifact,
    AuditEvent,
    ErrorInfo,
    GateResult,
    PipelineRun,
    ReviewHandoff,
    Scenario,
    StageAttempt,
    StageRecord,
    TaskBrief,
)
from .gates import HandoffContractViolation, check_handoff, evaluate_output
from .providers import ModelProvider, ProviderError, UnknownOutcome, estimate_tokens
from .telemetry import audit, gate_results, retries, stage_outcomes, tokens, tracer


class RunState(TypedDict, total=False):
    halt: bool


@dataclass
class RunContext:
    run: PipelineRun
    brief: TaskBrief
    provider: ModelProvider
    scenario: Scenario
    deadline_at: float
    max_attempts: int
    token_budget: int
    backoff_base: float
    backoff_cap: float
    artifacts: dict[str, BaseModel] = field(default_factory=dict)
    tokens_used: int = 0
    failure: ErrorInfo | None = None
    status_override: str | None = None
    started: float = field(default_factory=time.monotonic)

    def event(self, action: str, resource: str, outcome: str) -> None:
        self.run.audit.append(
            AuditEvent(
                at=datetime.now(UTC),
                action=action,
                actor=self.run.caller_id,
                resource=resource,
                outcome=outcome,
            )
        )

    def fail(self, code: str, message: str, stage: str | None) -> None:
        self.failure = ErrorInfo(code=code, message=message, stage=stage)


def _artifact(stage: str, contract: str, model: BaseModel) -> Artifact:
    body = model.model_dump_json()
    digest = hashlib.sha256(body.encode()).hexdigest()
    summary = {
        "planner": "Questions and success criteria",
        "researcher": "Sources and sourced findings",
        "writer": "Draft sections with citations",
        "reviewer": "Verdict and checks",
    }[stage]
    return Artifact(
        id=f"{stage}-{digest[:12]}",
        stage=stage,  # type: ignore[arg-type]
        contract=contract,
        sha256=digest,
        size_bytes=len(body.encode()),
        summary=summary,
    )


async def run_stage(ctx: RunContext, agent: Agent) -> bool:
    """Run one stage to a validated artifact, or record why it stopped. Returns True on pass."""
    record = StageRecord(
        stage=agent.name,
        order=agent.order,
        status="failed",
        input_contract=agent.input_contract,
        output_contract=agent.output_contract,
    )
    ctx.run.stages.append(record)
    ctx.event("stage.started", f"stage/{agent.name}", "started")
    stage_started = time.monotonic()

    payload = agent.build_input(ctx.artifacts)
    try:
        check_handoff(agent.input_model, payload, agent.input_contract)
    except HandoffContractViolation as violation:
        record.gate = GateResult(passed=False, rules=["handoff"], violations=violation.violations)
        record.status = "failed"
        ctx.fail("HANDOFF_CONTRACT_VIOLATION", "Input artifact does not match its contract", agent.name)
        ctx.event("stage.handoff_rejected", f"stage/{agent.name}", "rejected")
        stage_outcomes.labels(stage=agent.name, status="failed").inc()
        return False
    record.input = payload

    notes: list[str] = []
    with tracer.start_as_current_span(f"stage.{agent.name}") as span:
        span.set_attribute("p26.stage", agent.name)
        for attempt_number in range(1, ctx.max_attempts + 1):
            attempt = StageAttempt(number=attempt_number, outcome="passed")
            record.attempts.append(attempt)
            remaining = ctx.deadline_at - time.monotonic()
            if remaining <= 0:
                attempt.outcome = "timed_out"
                record.status = "timed_out"
                ctx.fail(
                    "DEADLINE_EXCEEDED",
                    "The run deadline ended before this stage finished",
                    agent.name,
                )
                break
            estimate = estimate_tokens(agent.system_prompt + json.dumps(payload))
            if ctx.tokens_used + estimate > ctx.token_budget:
                record.status = "failed"
                ctx.fail(
                    "TOKEN_BUDGET_EXCEEDED",
                    "The token budget cannot cover the next call",
                    agent.name,
                )
                break

            user = json.dumps({**payload, "repair_notes": notes}, sort_keys=True)
            call_started = time.monotonic()
            try:
                reply = await asyncio.wait_for(
                    ctx.provider.generate(
                        stage=agent.name,
                        system=agent.system_prompt,
                        user=user,
                        attempt=attempt_number,
                        scenario=ctx.scenario,
                    ),
                    timeout=remaining,
                )
            except TimeoutError:
                attempt.outcome, attempt.latency_ms = "timed_out", _ms(call_started)
                record.status = "timed_out"
                ctx.fail("DEADLINE_EXCEEDED", "The run deadline ended during this stage", agent.name)
                ctx.event("stage.timed_out", f"stage/{agent.name}", "timed_out")
                break
            except UnknownOutcome:
                attempt.outcome, attempt.latency_ms = "unknown_outcome", _ms(call_started)
                record.status = "unknown_outcome"
                ctx.fail(
                    "UNKNOWN_REMOTE_OUTCOME",
                    "The provider outcome is unknown. Not retried.",
                    agent.name,
                )
                ctx.event("stage.unknown_outcome", f"stage/{agent.name}", "unknown")
                break
            except ProviderError as error:
                attempt.outcome, attempt.category = "provider_error", error.category
                attempt.retryable, attempt.latency_ms = error.retryable, _ms(call_started)
                retries_left = attempt_number < ctx.max_attempts
                delay = min(ctx.backoff_cap, ctx.backoff_base * 2 ** (attempt_number - 1))
                if error.retryable and retries_left and delay < ctx.deadline_at - time.monotonic():
                    retries.labels(stage=agent.name, category=error.category).inc()
                    ctx.event("stage.retry_scheduled", f"stage/{agent.name}", error.category)
                    await asyncio.sleep(delay)
                    continue
                record.status = "failed"
                ctx.fail("PROVIDER_FAILED", error.message, agent.name)
                break

            spent = reply.prompt_tokens + reply.completion_tokens
            ctx.tokens_used += spent
            record.tokens += spent
            tokens.labels(stage=agent.name).inc(spent)
            output, gate = evaluate_output(
                agent.output_model,
                agent.semantic_check,
                reply.text,
                ctx.artifacts,
                agent.gate_rules,
            )
            attempt.latency_ms, attempt.tokens = _ms(call_started), spent
            attempt.violations = gate.violations
            record.gate = gate
            gate_results.labels(stage=agent.name, result="pass" if gate.passed else "fail").inc()
            if gate.passed and output is not None:
                attempt.outcome = "passed"
                record.status = "passed"
                record.output = output.model_dump(mode="json")
                ctx.artifacts[agent.name] = output
                artifact = _artifact(agent.name, agent.output_contract, output)
                ctx.run.artifacts.append(artifact)
                record.artifact_id = artifact.id
                ctx.event("stage.gate_passed", f"stage/{agent.name}", "passed")
                break

            attempt.outcome = "gate_failed"
            notes = sorted({violation.code for violation in gate.violations})
            ctx.event("stage.gate_failed", f"stage/{agent.name}", ",".join(notes) or "failed")
            if attempt_number == ctx.max_attempts:
                record.status = "gate_failed"
                ctx.fail(
                    "STAGE_GATE_FAILED",
                    "Stage output failed its validation gate on every attempt",
                    agent.name,
                )
                break

    record.latency_ms = _ms(stage_started)
    stage_outcomes.labels(stage=agent.name, status=record.status).inc()
    if record.status == "passed":
        ctx.event("stage.completed", f"stage/{agent.name}", "passed")
    audit("stage", run_id=str(ctx.run.id), stage=agent.name, status=record.status)
    return record.status == "passed"


def _ms(since: float) -> float:
    return round((time.monotonic() - since) * 1000, 2)


def build_graph(ctx: RunContext):
    async def intake(state: RunState) -> RunState:
        ctx.event("run.accepted", f"run/{ctx.run.id}", "accepted")
        ctx.artifacts["brief"] = ctx.brief
        return {"halt": False}

    def stage_node(agent: Agent):
        async def node(state: RunState) -> RunState:
            return {"halt": not await run_stage(ctx, agent)}

        return node

    async def finalize(state: RunState) -> RunState:
        for agent in AGENTS:
            if not any(stage.stage == agent.name for stage in ctx.run.stages):
                ctx.run.stages.append(
                    StageRecord(
                        stage=agent.name,
                        order=agent.order,
                        status="not_run",
                        input_contract=agent.input_contract,
                        output_contract=agent.output_contract,
                    )
                )
        ctx.run.stages.sort(key=lambda stage: stage.order)
        review = ctx.artifacts.get("reviewer")
        if ctx.failure is not None:
            ctx.run.failure = ctx.failure
            ctx.run.status = _status_for(ctx.failure.code)
        elif isinstance(review, ReviewHandoff):
            ctx.run.status = "succeeded" if review.verdict == "approve" else "needs_revision"
        draft = ctx.artifacts.get("writer")
        if draft is not None:
            ctx.run.result = {
                "draft": draft.model_dump(mode="json"),
                "review": review.model_dump(mode="json") if review is not None else None,
            }
        ctx.run.total_tokens = ctx.tokens_used
        ctx.run.latency_ms = _ms(ctx.started)
        ctx.run.completed_at = datetime.now(UTC)
        ctx.event("run.finished", f"run/{ctx.run.id}", ctx.run.status)
        return {"halt": True}

    graph = StateGraph(RunState)
    graph.add_node("intake", intake)
    graph.add_node("finalize", finalize)
    chain = ["intake"]
    for agent in AGENTS:
        graph.add_node(agent.name, stage_node(agent))
        chain.append(agent.name)
    graph.add_edge(START, "intake")
    for current, following in zip(chain, chain[1:] + ["finalize"], strict=True):
        graph.add_conditional_edges(
            current,
            lambda state: "halt" if state.get("halt") else "continue",
            {"continue": following, "halt": "finalize"},
        )
    graph.add_edge("finalize", END)
    return graph.compile()


def _status_for(code: str) -> str:
    return {
        "STAGE_GATE_FAILED": "gate_failed",
        "DEADLINE_EXCEEDED": "timed_out",
        "UNKNOWN_REMOTE_OUTCOME": "unknown_outcome",
    }.get(code, "failed")


async def run_pipeline(ctx: RunContext) -> PipelineRun:
    graph = build_graph(ctx)
    await graph.ainvoke({"halt": False})
    return ctx.run
