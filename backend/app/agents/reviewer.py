"""Stage 4 - reviewer: checks groundedness and coverage, then issues the run verdict."""

from pydantic import BaseModel

from ..contracts import DraftHandoff, GateViolation, ResearchHandoff, ReviewHandoff, ReviewInput
from .base import Agent

REQUIRED_CHECKS = {"citations_grounded", "coverage_complete", "handoffs_valid"}


class ReviewerAgent(Agent):
    name = "reviewer"
    order = 4
    purpose = "Verify the draft against the research and return approve or revise with checks."
    input_model = ReviewInput
    output_model = ReviewHandoff
    input_contract = "p26.draft+research/v1"
    output_contract = "p26.review/v1"
    system_prompt = (
        "You are the reviewer. Check that every citation resolves, that coverage is complete, and "
        "that handoffs are valid. Return approve only when every check passes and no issues remain."
    )
    gate_rules = (
        "schema: ReviewHandoff",
        "required checks are present",
        "verdict agrees with checks and issues",
    )

    def build_input(self, artifacts: dict[str, BaseModel]) -> dict:
        draft = artifacts["writer"]
        research = artifacts["researcher"]
        assert isinstance(draft, DraftHandoff) and isinstance(research, ResearchHandoff)
        return {
            "draft": draft.model_dump(mode="json"),
            "research": research.model_dump(mode="json"),
        }

    def semantic_check(self, output: BaseModel, artifacts: dict[str, BaseModel]) -> list[GateViolation]:
        assert isinstance(output, ReviewHandoff)
        violations: list[GateViolation] = []
        names = {check.name for check in output.checks}
        if not REQUIRED_CHECKS <= names:
            missing = ", ".join(sorted(REQUIRED_CHECKS - names))
            violations.append(GateViolation(code="MISSING_CHECK", message=f"Missing checks: {missing}"))
        all_passed = all(check.passed for check in output.checks)
        if output.verdict == "approve" and (not all_passed or output.issues):
            violations.append(
                GateViolation(
                    code="VERDICT_INCONSISTENT",
                    message="Approve needs passing checks and no issues",
                )
            )
        if output.verdict == "revise" and not output.issues:
            violations.append(GateViolation(code="VERDICT_INCONSISTENT", message="Revise needs at least one issue"))
        return violations
