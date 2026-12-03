"""Stage 2 - researcher: gathers sources from the fixture corpus and answers each question."""

from pydantic import BaseModel

from ..contracts import GateViolation, PlanHandoff, ResearchHandoff
from ..corpus import CORPUS
from .base import Agent

CORPUS_TITLES = {str(doc["title"]) for doc in CORPUS}


class ResearcherAgent(Agent):
    name = "researcher"
    order = 2
    purpose = "Cite only corpus sources and answer every planned question with a sourced finding."
    input_model = PlanHandoff
    output_model = ResearchHandoff
    input_contract = "p26.plan/v1"
    output_contract = "p26.research/v1"
    system_prompt = (
        "You are the researcher. Use only the provided corpus titles and excerpts as sources. "
        "Every finding must cite source ids that appear in your sources list. Never invent a source."
    )
    gate_rules = (
        "schema: ResearchHandoff",
        "sources come from the corpus",
        "source ids are unique",
        "every citation resolves to a source",
        "every planned question has a finding",
    )

    def build_input(self, artifacts: dict[str, BaseModel]) -> dict:
        return artifacts["planner"].model_dump(mode="json")

    def semantic_check(self, output: BaseModel, artifacts: dict[str, BaseModel]) -> list[GateViolation]:
        assert isinstance(output, ResearchHandoff)
        plan = artifacts["planner"]
        assert isinstance(plan, PlanHandoff)
        violations: list[GateViolation] = []
        ids = [source.id for source in output.sources]
        if len(set(ids)) != len(ids):
            violations.append(GateViolation(code="DUPLICATE_SOURCE", message="Source ids must be unique"))
        for source in output.sources:
            if source.title not in CORPUS_TITLES:
                violations.append(
                    GateViolation(code="UNKNOWN_SOURCE", message=f"Source {source.id} is not in the corpus")
                )
        known = set(ids)
        cited = {cid for finding in output.findings for cid in finding.source_ids}
        if cited - known:
            violations.append(
                GateViolation(code="UNKNOWN_CITATION", message="A finding cites a source that is not listed")
            )
        covered = {finding.question_index for finding in output.findings}
        if any(index >= len(plan.questions) for index in covered):
            violations.append(
                GateViolation(
                    code="QUESTION_OUT_OF_RANGE",
                    message="A finding answers a question that was not planned",
                )
            )
        elif covered != set(range(len(plan.questions))):
            violations.append(
                GateViolation(code="UNCOVERED_QUESTION", message="Every planned question needs a finding")
            )
        if output.topic != plan.topic:
            violations.append(GateViolation(code="TOPIC_DRIFT", message="Research topic differs from the plan"))
        return violations
