# Architecture

## Flow

```mermaid
flowchart LR
  UI[React UI] -->|/api via nginx| API[FastAPI]
  API --> SVC[PipelineService]
  SVC --> ORCH[LangGraph orchestrator]
  ORCH --> P[planner] --> R[researcher] --> W[writer] --> V[reviewer]
  ORCH --> STORE[(PostgreSQL pipeline_runs)]
  ORCH --> PROV[fixture | azure_openai]
```

Each stage runs through `run_stage`: handoff check on the input contract, then a bounded attempt loop
(deadline, token budget, provider call), then the validation gate on the proposed output. A passing output
becomes a typed artifact with a SHA-256 digest. A failing gate repairs (up to the attempt limit) or stops the run.

## Handoff contracts

| Boundary | Input contract | Output contract | Key gate rules |
|---|---|---|---|
| brief -> planner | `p26.brief/v1` | `p26.plan/v1` | topic matches brief; questions distinct |
| planner -> researcher | `p26.plan/v1` | `p26.research/v1` | sources from corpus; citations resolve; every question covered |
| researcher -> writer | `p26.research/v1` | `p26.draft/v1` | citations resolve; headings unique |
| writer -> reviewer | `p26.draft+research/v1` | `p26.review/v1` | required checks present; verdict agrees with checks and issues |

Live JSON Schemas: `GET /api/v1/contracts`.

## Run lifecycle

`in_progress` -> `succeeded` | `needs_revision` | `gate_failed` | `failed` | `timed_out` | `unknown_outcome`.
A run still `in_progress` past the stale window is reported as `unknown_outcome` on read.

## Threat model (summary)

| Threat | Control | Test |
|---|---|---|
| Spoofing | X-API-Key, constant-time compare | test_api_contract: missing/unknown key 401 |
| Tampering | Contracts with extra=forbid; handoff check; citation pattern | test_gates, test_adversarial |
| Repudiation | Audit events per run; structured audit log lines | test_orchestrator audit test, /runs/{id}/audit |
| Information disclosure | Tenant-scoped reads (404); no content in logs/spans; fixed violation messages | test_api_contract scoped tests, test_gates no-echo |
| Denial of service | Deadline, attempt limit, token budget, capacity 429, body bounds | test_orchestrator deadline/budget, capacity test |
| Elevation of privilege | Viewer cannot create; identity must match credential; metrics operator-only | test_viewer..., test_identity..., test_metrics... |

Residual risks: the fixture is not a real model, so injected-instruction resistance is tested structurally,
not against a live model. Shared-key authentication is a learning simplification (see ADR 0001 and README).
