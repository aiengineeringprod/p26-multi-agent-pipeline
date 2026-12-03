"""Handoff checks and per-stage validation gates.

Two different checks guard every stage boundary:

* A handoff check validates the artifact a stage is ABOUT to consume against that stage's input
  contract. A mismatch means the upstream artifact was tampered with, or is from another contract
  version. The run fails with HANDOFF_CONTRACT_VIOLATION and the stage never starts.
* A validation gate validates the output a stage PROPOSES: JSON shape, the typed contract, then
  semantic rules that need upstream context (citations must exist, questions must be covered).
  A failed gate is retried with repair notes, up to the attempt limit, then the run stops.

Violation messages name fields and rule codes only. They never echo model text or input values,
because both can carry untrusted content.
"""

import json
from typing import Any

from pydantic import BaseModel, ValidationError

from .contracts import GateResult, GateViolation


class HandoffContractViolation(Exception):
    def __init__(self, contract: str, violations: list[GateViolation]):
        self.contract = contract
        self.violations = violations
        super().__init__(f"{contract}: {len(violations)} violation(s)")


def _schema_violation(model: type[BaseModel], exc: ValidationError) -> GateViolation:
    locations = sorted({".".join(str(part) for part in error["loc"]) or "root" for error in exc.errors()})
    return GateViolation(
        code="SCHEMA_INVALID",
        message=f"Fields failing {model.__name__}: {', '.join(locations)}"[:300],
    )


def check_handoff(model: type[BaseModel], payload: Any, contract: str) -> BaseModel:
    """Validate an upstream artifact before a stage consumes it. Raises on any violation."""
    if not isinstance(payload, dict):
        raise HandoffContractViolation(
            contract,
            [GateViolation(code="SCHEMA_INVALID", message="Artifact is not a JSON object")],
        )
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise HandoffContractViolation(contract, [_schema_violation(model, exc)]) from exc


def evaluate_output(
    model: type[BaseModel],
    semantic_check,
    text: str,
    artifacts: dict[str, BaseModel],
    rules: tuple[str, ...],
) -> tuple[BaseModel | None, GateResult]:
    """Run the validation gate over one raw stage reply.

    Order: JSON object -> typed contract -> semantic rules. Any failure fails the gate.
    """
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        violation = GateViolation(code="MALFORMED_OUTPUT", message="Stage reply is not a JSON object")
        return None, GateResult(passed=False, rules=list(rules), violations=[violation])
    try:
        output = model.model_validate(data)
    except ValidationError as exc:
        return None, GateResult(passed=False, rules=list(rules), violations=[_schema_violation(model, exc)])
    violations = list(semantic_check(output, artifacts))
    if violations:
        return None, GateResult(passed=False, rules=list(rules), violations=violations)
    return output, GateResult(passed=True, rules=list(rules), violations=[])
