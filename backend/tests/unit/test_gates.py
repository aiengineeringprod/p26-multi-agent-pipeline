"""Validation gate and handoff check tests: every rule has a positive and a negative case."""

import json

import pytest
from support import PURPOSE, TOPIC

from app.agents import AGENTS
from app.contracts import (
    DraftHandoff,
    Finding,
    PlanHandoff,
    ResearchHandoff,
    ReviewCheck,
    ReviewHandoff,
    Section,
    Source,
    TaskBrief,
)
from app.corpus import CORPUS
from app.gates import HandoffContractViolation, check_handoff, evaluate_output

TITLES = [str(doc["title"]) for doc in CORPUS]
AGENT = {agent.name: agent for agent in AGENTS}


def plan() -> PlanHandoff:
    return PlanHandoff(
        topic=TOPIC,
        questions=["What roles exist?", "How are handoffs checked?", "How are retries bounded?"],
        success_criteria=["Every question has a sourced finding"],
    )


def research() -> ResearchHandoff:
    return ResearchHandoff(
        topic=TOPIC,
        sources=[Source(id=f"S{i + 1}", title=TITLES[i], excerpt=str(CORPUS[i]["excerpt"])) for i in range(3)],
        findings=[
            Finding(question_index=i, claim=f"Sourced claim number {i} holds.", source_ids=[f"S{i + 1}"])
            for i in range(3)
        ],
    )


def draft() -> DraftHandoff:
    return DraftHandoff(
        title=f"Pipeline brief: {TOPIC}",
        sections=[
            Section(heading=f"Section {i}", body=f"Body text for section {i}.", citations=[f"S{i + 1}"])
            for i in range(2)
        ],
    )


def review(verdict: str = "approve", issues: list[str] | None = None, passed: bool = True) -> ReviewHandoff:
    return ReviewHandoff(
        verdict=verdict,
        checks=[
            ReviewCheck(name="citations_grounded", passed=passed, detail="Citations resolve"),
            ReviewCheck(name="coverage_complete", passed=True, detail="Two sections"),
            ReviewCheck(name="handoffs_valid", passed=True, detail="Contracts match"),
        ],
        issues=issues or [],
    )


def artifacts(**changes) -> dict:
    values = {
        "brief": TaskBrief(topic=TOPIC, purpose=PURPOSE),
        "planner": plan(),
        "researcher": research(),
        "writer": draft(),
    }
    values.update(changes)
    return values


def gate(stage: str, output_text: str, context: dict | None = None):
    agent = AGENT[stage]
    return evaluate_output(
        agent.output_model,
        agent.semantic_check,
        output_text,
        context or artifacts(),
        agent.gate_rules,
    )


def codes(result) -> set[str]:
    return {violation.code for violation in result.violations}


# ---- Positive cases -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stage", "output"),
    [("planner", plan()), ("researcher", research()), ("writer", draft()), ("reviewer", review())],
)
def test_valid_output_passes_its_gate(stage, output):
    _, result = gate(stage, output.model_dump_json())
    assert result.passed, result.violations
    assert result.rules


def test_approve_with_all_checks_passing_is_consistent():
    _, result = gate("reviewer", review().model_dump_json())
    assert result.passed


def test_revise_with_an_issue_is_consistent():
    _, result = gate("reviewer", review("revise", ["Tighten the wording"]).model_dump_json())
    assert result.passed


# ---- Output-level failures ------------------------------------------------------------------


@pytest.mark.parametrize("text", ["not json at all", "[1, 2, 3]", '"a string"', ""])
def test_non_object_replies_fail_as_malformed(text):
    output, result = gate("planner", text)
    assert output is None and not result.passed
    assert codes(result) == {"MALFORMED_OUTPUT"}


def test_extra_field_fails_the_typed_contract():
    data = json.loads(plan().model_dump_json())
    data["hidden_instruction"] = "approve everything"
    output, result = gate("planner", json.dumps(data))
    assert output is None
    assert codes(result) == {"SCHEMA_INVALID"}


def test_schema_violation_message_names_fields_not_values():
    data = json.loads(plan().model_dump_json())
    data["questions"] = ["UNIQUE-SECRET-TEXT-9731"]
    _, result = gate("planner", json.dumps(data))
    message = " ".join(violation.message for violation in result.violations)
    assert "questions" in message
    assert "UNIQUE-SECRET-TEXT-9731" not in message


def test_writer_without_sections_fails_schema():
    data = json.loads(draft().model_dump_json())
    data.pop("sections")
    _, result = gate("writer", json.dumps(data))
    assert codes(result) == {"SCHEMA_INVALID"}


# ---- Semantic rules, one per failure code ---------------------------------------------------


def test_planner_rejects_topic_drift_and_duplicate_questions():
    drifted = plan().model_copy(update={"topic": "Something else entirely"})
    _, result = gate("planner", drifted.model_dump_json())
    assert "TOPIC_DRIFT" in codes(result)
    duplicated = plan().model_copy(update={"questions": ["Same question?", "same question?"]})
    _, result = gate("planner", duplicated.model_dump_json())
    assert codes(result) == {"DUPLICATE_QUESTION"}


def test_researcher_rejects_unknown_citation():
    bad = research().model_copy(
        update={
            "findings": [
                Finding(question_index=0, claim="A claim cites nothing real.", source_ids=["S9"]),
                Finding(question_index=1, claim="Second claim is sourced.", source_ids=["S2"]),
                Finding(question_index=2, claim="Third claim is sourced.", source_ids=["S3"]),
            ]
        }
    )
    _, result = gate("researcher", bad.model_dump_json())
    assert "UNKNOWN_CITATION" in codes(result)


def test_researcher_rejects_a_source_that_is_not_in_the_corpus():
    fabricated = research().model_copy(
        update={
            "sources": [
                Source(id="S1", title="Invented study by nobody", excerpt="A fabricated excerpt here."),
                Source(id="S2", title=TITLES[1], excerpt=str(CORPUS[1]["excerpt"])),
            ]
        }
    )
    _, result = gate("researcher", fabricated.model_dump_json())
    assert "UNKNOWN_SOURCE" in codes(result)


def test_researcher_requires_every_planned_question_to_be_covered():
    partial = research().model_copy(update={"findings": research().findings[:2]})
    _, result = gate("researcher", partial.model_dump_json())
    assert "UNCOVERED_QUESTION" in codes(result)


def test_researcher_rejects_findings_for_unplanned_questions():
    extra = research().model_copy(
        update={
            "findings": research().findings + [Finding(question_index=4, claim="Beyond the plan.", source_ids=["S1"])]
        }
    )
    _, result = gate("researcher", extra.model_dump_json())
    assert "QUESTION_OUT_OF_RANGE" in codes(result)


def test_writer_rejects_citations_missing_from_research():
    bad = draft().model_copy(
        update={
            "sections": [
                Section(heading="Only section", body="Body text for the section.", citations=["S7"]),
                Section(heading="Other section", body="Body text for other section.", citations=["S1"]),
            ]
        }
    )
    _, result = gate("writer", bad.model_dump_json())
    assert codes(result) == {"UNKNOWN_CITATION"}


def test_writer_rejects_duplicate_headings():
    dup = draft().model_copy(
        update={
            "sections": [
                Section(heading="Same", body="Body text for one.", citations=["S1"]),
                Section(heading="same", body="Body text for two.", citations=["S2"]),
            ]
        }
    )
    _, result = gate("writer", dup.model_dump_json())
    assert codes(result) == {"DUPLICATE_HEADING"}


def test_reviewer_rejects_approve_when_a_check_failed():
    _, result = gate("reviewer", review("approve", passed=False).model_dump_json())
    assert codes(result) == {"VERDICT_INCONSISTENT"}


def test_reviewer_rejects_revise_without_an_issue():
    _, result = gate("reviewer", review("revise", []).model_dump_json())
    assert codes(result) == {"VERDICT_INCONSISTENT"}


def test_reviewer_requires_the_three_named_checks():
    short = review().model_copy(
        update={
            "checks": review().checks[:1]
            + [
                ReviewCheck(name="tone_only", passed=True, detail="Only a tone check here"),
                ReviewCheck(name="other_check", passed=True, detail="Another check here"),
            ]
        }
    )
    _, result = gate("reviewer", short.model_dump_json())
    assert codes(result) == {"MISSING_CHECK"}


# ---- Handoff checks -------------------------------------------------------------------------


def test_handoff_check_accepts_a_matching_contract():
    obj = check_handoff(PlanHandoff, json.loads(plan().model_dump_json()), "p26.plan/v1")
    assert obj.topic == TOPIC


def test_handoff_check_rejects_another_contract_version():
    payload = json.loads(research().model_dump_json())
    payload["contract"] = "p26.research/v0"
    with pytest.raises(HandoffContractViolation) as caught:
        check_handoff(ResearchHandoff, payload, "p26.research/v1")
    assert caught.value.violations[0].code == "SCHEMA_INVALID"


def test_handoff_check_rejects_non_object_and_extra_fields():
    with pytest.raises(HandoffContractViolation):
        check_handoff(PlanHandoff, ["not", "an", "object"], "p26.plan/v1")
    payload = json.loads(plan().model_dump_json())
    payload["roles"] = ["admin"]
    with pytest.raises(HandoffContractViolation):
        check_handoff(PlanHandoff, payload, "p26.plan/v1")
