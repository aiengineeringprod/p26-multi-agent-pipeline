"""The agent contract every pipeline stage implements.

An agent declares its input and output contracts, a system prompt, the names of its gate rules,
and two methods: how to build its input from upstream artifacts, and the semantic checks its output
must pass. Schema and JSON checks live in gates.py and run for every agent the same way.
"""

from abc import ABC, abstractmethod

from pydantic import BaseModel

from ..contracts import GateViolation, StageName


class Agent(ABC):
    name: StageName
    order: int
    purpose: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    input_contract: str
    output_contract: str
    system_prompt: str
    gate_rules: tuple[str, ...]

    @abstractmethod
    def build_input(self, artifacts: dict[str, BaseModel]) -> dict:
        """Return the JSON-able input for this stage, built only from upstream artifacts."""

    @abstractmethod
    def semantic_check(self, output: BaseModel, artifacts: dict[str, BaseModel]) -> list[GateViolation]:
        """Rules that need upstream context. An empty list means the output may be used."""
