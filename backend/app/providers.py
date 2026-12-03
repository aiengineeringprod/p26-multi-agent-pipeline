"""Model adapters behind one interface.

`fixture` is the default: deterministic, offline, and it reads the stage's typed input from the
user message, so the same brief always yields the same artifacts. It is not model inference.
`azure_openai` uses LangChain's AzureChatOpenAI when configured (key or managed identity). It is
not verified live in this project.
"""

import asyncio
import json
from dataclasses import dataclass
from typing import Literal, Protocol

from .config import Settings
from .corpus import CORPUS

Category = Literal["rate_limit", "dependency_timeout", "dependency_unavailable", "configuration"]


class ProviderError(Exception):
    """A provider failure with a normalised category. Messages are fixed, never provider text."""

    def __init__(self, category: Category, retryable: bool, message: str):
        self.category = category
        self.retryable = retryable
        self.message = message
        super().__init__(category)


class UnknownOutcome(Exception):
    """The call was sent but no confirmed reply arrived. Never retried, never reported as success."""


@dataclass(frozen=True)
class ModelReply:
    text: str
    prompt_tokens: int
    completion_tokens: int


class ModelProvider(Protocol):
    name: str
    configured: bool
    model: str | None
    capabilities: frozenset[str]

    async def generate(self, *, stage: str, system: str, user: str, attempt: int, scenario: str) -> ModelReply: ...


def estimate_tokens(text: str) -> int:
    """Conservative, provider-independent estimate: about four characters per token."""
    return max(1, len(text) // 4)


QUESTION_TEMPLATES = (
    "What does {topic} require from the planning stage?",
    "How are stage handoffs for {topic} validated before use?",
    "How are failures and retries for {topic} bounded?",
)


class FixtureProvider:
    name = "fixture"
    configured = True
    model = "fixture-deterministic-v1"
    capabilities = frozenset({"fault_injection", "structured_output"})

    async def generate(self, *, stage: str, system: str, user: str, attempt: int, scenario: str) -> ModelReply:
        if scenario == "deadline_exceeded" and stage == "reviewer":
            await asyncio.sleep(10)  # cancelled by the stage deadline long before this returns
        self._inject(stage, attempt, scenario)
        payload = json.loads(user)
        notes = payload.pop("repair_notes", [])
        text = self._reply(stage, payload, attempt, scenario, notes)
        return ModelReply(
            text=text,
            prompt_tokens=estimate_tokens(system + user),
            completion_tokens=estimate_tokens(text),
        )

    @staticmethod
    def _inject(stage: str, attempt: int, scenario: str) -> None:
        if scenario == "rate_limited_once" and stage == "planner" and attempt == 1:
            raise ProviderError("rate_limit", True, "Provider rate limit reached")
        if scenario == "timeout_once" and stage == "researcher" and attempt == 1:
            raise ProviderError("dependency_timeout", True, "Provider timed out")
        if scenario == "unknown_outcome" and stage == "writer":
            raise UnknownOutcome()

    def _reply(self, stage: str, payload: dict, attempt: int, scenario: str, notes: list) -> str:
        if stage == "planner":
            return json.dumps(self._plan(payload))
        if stage == "researcher":
            repair = attempt > 1 and "UNKNOWN_CITATION" in notes
            bad = scenario == "researcher_bad_citation" and attempt == 1
            return json.dumps(self._research(payload, bad_citation=bad and not repair))
        if stage == "writer":
            draft = self._draft(payload)
            if scenario == "writer_schema_violation":
                draft.pop("sections")
            return json.dumps(draft)
        return json.dumps(self._review(payload, revise=scenario == "review_requests_revision"))

    @staticmethod
    def _plan(brief: dict) -> dict:
        topic = brief["topic"]
        return {
            "contract": "p26.plan/v1",
            "topic": topic,
            "questions": [template.format(topic=topic) for template in QUESTION_TEMPLATES],
            "success_criteria": [
                "Every question has at least one sourced finding",
                "Every claim cites a source from the corpus",
            ],
        }

    @staticmethod
    def _research(plan: dict, bad_citation: bool) -> dict:
        questions = plan["questions"]
        words = {word.strip("?.,").lower() for question in questions for word in question.split()}
        chosen = [doc for doc in CORPUS if words & set(doc["tags"])][:6]
        for doc in CORPUS:
            if len(chosen) >= 2:
                break
            if doc not in chosen:
                chosen.append(doc)
        sources = [
            {"id": f"S{index + 1}", "title": doc["title"], "excerpt": doc["excerpt"]}
            for index, doc in enumerate(chosen)
        ]
        findings = []
        for index, question in enumerate(questions):
            source = sources[index % len(sources)]
            citation = "S9" if bad_citation and index == 0 else source["id"]
            findings.append(
                {
                    "question_index": index,
                    "claim": f"{source['excerpt']} (answers: {question})",
                    "source_ids": [citation],
                }
            )
        return {
            "contract": "p26.research/v1",
            "topic": plan["topic"],
            "sources": sources,
            "findings": findings,
        }

    @staticmethod
    def _draft(research: dict) -> dict:
        sections = []
        headings = ("Roles and handoffs", "Validation and gates", "Failure, budgets and audit")
        for index, finding in enumerate(research["findings"][:3]):
            sections.append(
                {
                    "heading": headings[index],
                    "body": finding["claim"],
                    "citations": finding["source_ids"],
                }
            )
        return {
            "contract": "p26.draft/v1",
            "title": f"Pipeline brief: {research['topic']}"[:120],
            "sections": sections,
        }

    @staticmethod
    def _review(payload: dict, revise: bool) -> dict:
        draft, research = payload["draft"], payload["research"]
        source_ids = {source["id"] for source in research["sources"]}
        cited = {cid for section in draft["sections"] for cid in section["citations"]}
        grounded = cited <= source_ids
        checks = [
            {
                "name": "citations_grounded",
                "passed": grounded,
                "detail": "Every citation exists in the research sources",
            },
            {
                "name": "coverage_complete",
                "passed": len(draft["sections"]) >= 2,
                "detail": "At least two sections",
            },
            {
                "name": "handoffs_valid",
                "passed": True,
                "detail": "Draft and research match their contracts",
            },
        ]
        issues = ["Section wording could name the handoff boundary more precisely"] if revise else []
        verdict = "revise" if (revise or not all(c["passed"] for c in checks)) else "approve"
        if verdict == "revise" and not issues:
            issues = ["A citation or coverage check failed"]
        return {"contract": "p26.review/v1", "verdict": verdict, "checks": checks, "issues": issues}


class AzureOpenAIProvider:
    """Azure OpenAI via LangChain. Retries are disabled in the SDK; the shared policy decides."""

    name = "azure_openai"
    capabilities = frozenset({"structured_output"})

    def __init__(self, settings: Settings):
        self.model = settings.azure_deployment or None
        self.configured = bool(settings.azure_endpoint and settings.azure_deployment)
        self._settings = settings
        self._client = None

    def _chat(self):
        if self._client is None:
            from langchain_openai import AzureChatOpenAI

            options: dict[str, object] = {
                "azure_endpoint": self._settings.azure_endpoint,
                "azure_deployment": self._settings.azure_deployment,
                "api_version": self._settings.azure_api_version,
                "max_retries": 0,
                "temperature": 0,
                "timeout": 30,
            }
            if self._settings.azure_api_key:
                options["api_key"] = self._settings.azure_api_key
            else:
                from azure.identity import DefaultAzureCredential, get_bearer_token_provider

                provider = get_bearer_token_provider(
                    DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
                )
                options["azure_ad_token_provider"] = provider
            self._client = AzureChatOpenAI(**options)
        return self._client

    async def generate(self, *, stage: str, system: str, user: str, attempt: int, scenario: str) -> ModelReply:
        from langchain_core.messages import HumanMessage, SystemMessage

        try:
            reply = await self._chat().ainvoke([SystemMessage(content=system), HumanMessage(content=user)])
        except Exception as exc:  # normalised below; provider text is never copied
            name = type(exc).__name__
            if name in {"APITimeoutError", "TimeoutError"}:
                raise ProviderError("dependency_timeout", True, "Provider timed out") from None
            if name == "RateLimitError":
                raise ProviderError("rate_limit", True, "Provider rate limit reached") from None
            raise ProviderError("dependency_unavailable", False, "Provider call failed") from None
        usage = getattr(reply, "usage_metadata", None) or {}
        text = str(reply.content)
        return ModelReply(
            text=text,
            prompt_tokens=int(usage.get("input_tokens", estimate_tokens(system + user))),
            completion_tokens=int(usage.get("output_tokens", estimate_tokens(text))),
        )


def build_providers(settings: Settings) -> dict[str, ModelProvider]:
    return {"fixture": FixtureProvider(), "azure_openai": AzureOpenAIProvider(settings)}
