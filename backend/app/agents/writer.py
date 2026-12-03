"""Stage 3 - writer: drafts sections where every section cites research sources."""

from pydantic import BaseModel

from ..contracts import DraftHandoff, GateViolation, ResearchHandoff
from .base import Agent


class WriterAgent(Agent):
    name = "writer"
    order = 3
    purpose = "Draft a short brief whose every section cites research sources."
    input_model = ResearchHandoff
    output_model = DraftHandoff
    input_contract = "p26.research/v1"
    output_contract = "p26.draft/v1"
    system_prompt = (
        "You are the writer. Draft 2-5 sections. Each section cites one or more source ids from the "
        "research handoff. Do not add facts that no finding supports."
    )
    gate_rules = (
        "schema: DraftHandoff",
        "every citation resolves to a research source",
        "section headings are unique",
    )

    def build_input(self, artifacts: dict[str, BaseModel]) -> dict:
        return artifacts["researcher"].model_dump(mode="json")

    def semantic_check(self, output: BaseModel, artifacts: dict[str, BaseModel]) -> list[GateViolation]:
        assert isinstance(output, DraftHandoff)
        research = artifacts["researcher"]
        assert isinstance(research, ResearchHandoff)
        known = {source.id for source in research.sources}
        violations: list[GateViolation] = []
        cited = {cid for section in output.sections for cid in section.citations}
        if cited - known:
            violations.append(
                GateViolation(
                    code="UNKNOWN_CITATION",
                    message="A section cites a source that is not in research",
                )
            )
        headings = [section.heading.lower() for section in output.sections]
        if len(set(headings)) != len(headings):
            violations.append(GateViolation(code="DUPLICATE_HEADING", message="Section headings must be unique"))
        return violations
