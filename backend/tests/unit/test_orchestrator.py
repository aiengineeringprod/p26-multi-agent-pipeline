"""Pipeline state transitions: stage order, retries, gates, deadlines, budgets and handoffs."""

import pytest
from support import ENGINEER_KEY, PRINCIPALS, body, request, settings

from app.agents import ResearcherAgent
from app.contracts import RunRequest
from app.providers import FixtureProvider, build_providers
from app.service import PipelineService
from app.store import MemoryRunStore

ENGINEER = PRINCIPALS[ENGINEER_KEY]


async def execute(**changes):
    st = settings()
    service = PipelineService(MemoryRunStore(), build_providers(st), st)
    run, created = await service.submit(request(**changes), ENGINEER, "key-" + str(changes.get("scenario", "happy")))
    assert created
    return run


def stage(run, name):
    return next(item for item in run.stages if item.stage == name)


async def test_happy_path_passes_all_four_stages_in_order():
    run = await execute()
    assert run.status == "succeeded"
    assert [item.stage for item in run.stages] == ["planner", "researcher", "writer", "reviewer"]
    assert all(item.status == "passed" for item in run.stages)
    assert [artifact.stage for artifact in run.artifacts] == [
        "planner",
        "researcher",
        "writer",
        "reviewer",
    ]
    assert run.result and run.result["review"]["verdict"] == "approve"


async def test_each_stage_records_its_input_output_gate_and_contracts():
    run = await execute()
    researcher = stage(run, "researcher")
    assert researcher.input_contract == "p26.plan/v1"
    assert researcher.output_contract == "p26.research/v1"
    assert researcher.input["contract"] == "p26.plan/v1"
    assert researcher.output["contract"] == "p26.research/v1"
    assert researcher.gate and researcher.gate.passed
    assert "every citation resolves to a source" in researcher.gate.rules


async def test_rate_limit_is_retried_once_and_the_run_still_succeeds():
    run = await execute(scenario="rate_limited_once")
    planner = stage(run, "planner")
    assert run.status == "succeeded"
    assert [a.outcome for a in planner.attempts] == ["provider_error", "passed"]
    assert planner.attempts[0].category == "rate_limit" and planner.attempts[0].retryable


async def test_timeout_is_retried_within_the_deadline():
    run = await execute(scenario="timeout_once")
    assert stage(run, "researcher").attempts[0].category == "dependency_timeout"
    assert run.status == "succeeded"


async def test_gate_failure_is_repaired_with_repair_notes():
    run = await execute(scenario="researcher_bad_citation")
    researcher = stage(run, "researcher")
    assert [a.outcome for a in researcher.attempts] == ["gate_failed", "passed"]
    assert researcher.attempts[0].violations[0].code == "UNKNOWN_CITATION"
    assert run.status == "succeeded"


async def test_persistent_schema_violation_stops_the_run_at_the_writer():
    run = await execute(scenario="writer_schema_violation", max_stage_attempts=2)
    writer = stage(run, "writer")
    assert writer.status == "gate_failed"
    assert len(writer.attempts) == 2
    assert run.status == "gate_failed"
    assert run.failure.code == "STAGE_GATE_FAILED" and run.failure.stage == "writer"
    assert stage(run, "reviewer").status == "not_run"


async def test_attempt_limit_one_means_no_repair_attempt():
    run = await execute(scenario="writer_schema_violation", max_stage_attempts=1)
    assert len(stage(run, "writer").attempts) == 1
    assert run.status == "gate_failed"


async def test_review_revision_is_a_valid_terminal_verdict_not_a_failure():
    run = await execute(scenario="review_requests_revision")
    assert run.status == "needs_revision"
    assert run.failure is None
    assert run.result["review"]["verdict"] == "revise"


async def test_unknown_remote_outcome_is_terminal_and_never_retried():
    run = await execute(scenario="unknown_outcome")
    writer = stage(run, "writer")
    assert run.status == "unknown_outcome"
    assert len(writer.attempts) == 1
    assert writer.attempts[0].outcome == "unknown_outcome"
    assert run.failure.code == "UNKNOWN_REMOTE_OUTCOME"


async def test_deadline_cancels_a_stage_that_runs_too_long():
    run = await execute(scenario="deadline_exceeded", deadline_ms=300)
    reviewer = stage(run, "reviewer")
    assert run.status == "timed_out"
    assert reviewer.status == "timed_out"
    assert reviewer.attempts[0].outcome == "timed_out"
    assert run.failure.code == "DEADLINE_EXCEEDED"


async def test_token_budget_refuses_the_call_it_cannot_cover():
    run = await execute(token_budget=1000)
    assert run.status == "failed"
    assert run.failure.code == "TOKEN_BUDGET_EXCEEDED"
    assert run.total_tokens <= 1000


async def test_tampered_upstream_artifact_is_rejected_at_the_handoff(monkeypatch):
    def tampered(self, artifacts):
        payload = artifacts["planner"].model_dump(mode="json")
        payload["contract"] = "p26.plan/v0"
        return payload

    monkeypatch.setattr(ResearcherAgent, "build_input", tampered)
    run = await execute()
    researcher = stage(run, "researcher")
    assert run.failure.code == "HANDOFF_CONTRACT_VIOLATION"
    assert researcher.status == "failed"
    assert researcher.attempts == []  # the stage never called the model
    assert researcher.gate.violations[0].code == "SCHEMA_INVALID"


async def test_run_audit_records_the_stage_lifecycle():
    run = await execute()
    actions = [event.action for event in run.audit]
    assert actions[0] == "run.accepted"
    assert actions.count("stage.gate_passed") == 4
    assert actions[-1] == "run.finished"


async def test_fixture_provider_is_deterministic():
    provider = FixtureProvider()
    first = await provider.generate(
        stage="planner",
        system="s",
        user='{"topic": "Topic one", "purpose": "Purpose text"}',
        attempt=1,
        scenario="happy",
    )
    second = await provider.generate(
        stage="planner",
        system="s",
        user='{"topic": "Topic one", "purpose": "Purpose text"}',
        attempt=1,
        scenario="happy",
    )
    assert first.text == second.text
    assert first.prompt_tokens > 0 and first.completion_tokens > 0


async def test_unconfigured_azure_is_refused_before_any_call():
    st = settings()
    service = PipelineService(MemoryRunStore(), build_providers(st), st)
    with pytest.raises(Exception) as caught:
        await service.submit(RunRequest(**body(provider="azure_openai")), ENGINEER, "azure-key-1")
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"
