# ADR 0001: Typed handoff contracts with per-stage validation gates

- Status: accepted for this learning project
- Date: 2026-12-03

## Context
Four specialist agents must pass work in sequence. Model output is untrusted and can be malformed,
uncited or inconsistent. Passing free text between stages lets one stage's mistake silently become
the next stage's fact.

## Decision
1. Every stage boundary passes a versioned Pydantic model with `extra=forbid` and a literal `contract` field.
2. The receiving stage re-validates its input (handoff check). A mismatch fails the run before any model call.
3. Every stage output must pass a validation gate: JSON object, typed contract, then semantic rules that
   use upstream artifacts. Only gate-passed outputs become artifacts.
4. A failed gate is retried with repair notes up to a per-run attempt limit, then the run stops.
5. Orchestration uses LangGraph: a linear state graph with a conditional halt edge to finalize.
   Stage logic lives in one file per agent. The retry, deadline and budget loop is shared.

## Consequences
- Bad output stops at the stage that produced it, with a named violation code.
- Adding a stage means adding one agent file, one contract and one set of gate rules.
- Gate rules cost a second model-free check per stage. That is cheap next to the model call.
- Repair notes can cost one extra model call per gate failure. The attempt limit caps this.
- The reviewer's verdict is trusted only as far as its own checks agree with it. The gate enforces that agreement.

## Alternatives considered
- Free-text handoffs with a final reviewer only: rejected, errors propagate silently.
- Unbounded self-repair loops: rejected, unbounded cost and no clear end state.
- A framework-level agent router: rejected, the sequence is fixed and small, so a graph is sufficient.
