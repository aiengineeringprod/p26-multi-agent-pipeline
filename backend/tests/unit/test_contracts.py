"""Unit tests for the versioned handoff contracts and request bounds."""

import pytest
from pydantic import ValidationError
from support import TOPIC, request

from app.contracts import (
    CONTRACT_MODELS,
    Finding,
    PlanHandoff,
    ResearchHandoff,
    Source,
)

VALID_SOURCES = [
    {
        "id": "S1",
        "title": "Specialist stages and their roles",
        "excerpt": "Each stage owns one job here.",
    },
    {
        "id": "S2",
        "title": "Typed handoff contracts",
        "excerpt": "Every boundary passes a typed artifact.",
    },
]


def test_run_request_accepts_a_minimal_valid_brief():
    assert request().provider == "fixture"
    assert request().scenario == "happy"


@pytest.mark.parametrize(
    "changes",
    [
        {"deadline_ms": 99},  # below the minimum
        {"deadline_ms": 120001},  # above the maximum
        {"max_stage_attempts": 0},
        {"max_stage_attempts": 4},
        {"token_budget": 999},
        {"purpose": "hi"},  # shorter than 5 characters
        {"topic": "ab"},
        {"scenario": "drop_tables"},  # not a declared scenario
        {"provider": "unknown"},
        {"unexpected_field": True},  # extra fields are forbidden
    ],
)
def test_run_request_rejects_out_of_bounds_or_unknown_input(changes):
    with pytest.raises(ValidationError):
        request(**changes)


def test_run_request_boundary_values_are_accepted():
    assert request(deadline_ms=100, max_stage_attempts=1, token_budget=1000).deadline_ms == 100
    assert request(deadline_ms=120000, max_stage_attempts=3, token_budget=200000).max_stage_attempts == 3


def test_fingerprint_is_stable_and_changes_with_payload():
    first = request()
    assert first.fingerprint() == request().fingerprint()
    assert first.fingerprint() != request(topic="A different brief topic").fingerprint()


def test_every_handoff_carries_its_own_contract_version():
    assert set(CONTRACT_MODELS) == {
        "p26.brief/v1",
        "p26.plan/v1",
        "p26.research/v1",
        "p26.draft/v1",
        "p26.review/v1",
    }
    plan = PlanHandoff(topic=TOPIC, questions=["First question?", "Second question?"], success_criteria=["Sourced"])
    assert plan.contract == "p26.plan/v1"


def test_plan_requires_between_two_and_five_questions():
    with pytest.raises(ValidationError):
        PlanHandoff(topic=TOPIC, questions=["Only one question?"], success_criteria=["Sourced"])
    with pytest.raises(ValidationError):
        PlanHandoff(
            topic=TOPIC,
            questions=[f"Question {i}?" for i in range(6)],
            success_criteria=["Sourced"],
        )


def test_source_ids_must_match_the_declared_pattern():
    assert Source(**VALID_SOURCES[0]).id == "S1"
    with pytest.raises(ValidationError):
        Source(id="S0", title="Specialist stages", excerpt="Valid excerpt text here.")
    with pytest.raises(ValidationError):
        Source(id="source-1", title="Specialist stages", excerpt="Valid excerpt text here.")


def test_finding_question_index_is_bounded():
    with pytest.raises(ValidationError):
        Finding(question_index=5, claim="A sourced claim.", source_ids=["S1"])


def test_research_needs_two_sources_and_two_findings():
    with pytest.raises(ValidationError):
        ResearchHandoff(
            topic=TOPIC,
            sources=[VALID_SOURCES[0]],
            findings=[
                {"question_index": 0, "claim": "A sourced claim.", "source_ids": ["S1"]},
                {"question_index": 1, "claim": "Another claim.", "source_ids": ["S1"]},
            ],
        )


def test_wrong_contract_version_is_rejected_by_the_model():
    with pytest.raises(ValidationError):
        PlanHandoff(
            contract="p26.plan/v0",
            topic=TOPIC,
            questions=["A?", "B?"],
            success_criteria=["Sourced"],
        )
