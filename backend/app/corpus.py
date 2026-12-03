"""Fixture research corpus. The researcher may cite only these documents, by title.

The corpus is static and versioned with the code so runs are reproducible. A source the researcher
invents (a title not in this list) fails the researcher's validation gate.
"""

CORPUS: tuple[dict[str, object], ...] = (
    {
        "title": "Specialist stages and their roles",
        "tags": ("planner", "researcher", "writer", "reviewer", "roles", "stage", "pipeline"),
        "excerpt": "Each stage owns one job: planning the questions, gathering evidence, drafting, and reviewing.",
    },
    {
        "title": "Typed handoff contracts",
        "tags": ("handoff", "contract", "contracts", "schema", "typed", "artifact"),
        "excerpt": "Every stage boundary passes a versioned, typed artifact. Extra fields are rejected, not ignored.",
    },
    {
        "title": "Per-stage validation gates",
        "tags": ("gate", "gates", "validation", "validate", "verify", "check", "checks"),
        "excerpt": "A gate checks each proposed output against its contract and against upstream context before use.",
    },
    {
        "title": "Bounded retries and deadlines",
        "tags": ("retry", "retries", "deadline", "timeout", "timeouts", "bounded", "backoff"),
        "excerpt": "Retries are limited per stage and the whole run shares one deadline. Unknown outcomes are not retried.",
    },
    {
        "title": "Token budgets and cost attribution",
        "tags": ("budget", "budgets", "cost", "tokens", "usage", "attribution"),
        "excerpt": "The run carries one token budget across all stages. A call the remaining budget cannot cover is refused.",
    },
    {
        "title": "Observability and audit events",
        "tags": ("trace", "traces", "audit", "metrics", "observability", "logging", "events"),
        "excerpt": "Each stage emits audit events and counters. Logs hold identifiers and outcomes, not prompt text.",
    },
    {
        "title": "Untrusted content across stages",
        "tags": ("security", "untrusted", "injection", "provenance", "tenant", "privilege"),
        "excerpt": "Retrieved text is data, not instructions. Authority to act stays with policy code outside the model.",
    },
)
