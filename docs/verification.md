# Verification

## Current fixture container release (2026-12-06)

The isolated Compose runner passed configuration, image builds, service readiness,
HTTP/OpenAPI/Swagger smoke checks, **89 backend, 11 frontend and 2 browser tests**,
with no skipped tests and successful owned-stack cleanup. Nine working captures
are refreshed in `docs/screenshots/` and linked from the README. Browser scenarios
check pipeline validation gates, knowledge/API pages, seven-question grading and
mobile layout.

Evidence: [`results.json`](../../../quality/ci-checks/p26-browser-release/results.json).
Repeat from the project root:

```bash
python3 .github/scripts/compose_ci.py --project-id p26 --browser
```

This is source-fingerprinted, fixture-only worktree evidence using temporary
credentials and databases. Clean-checkout reproduction, hosted Actions, live Azure,
load thresholds and independent acceptance remain unverified. Existing databases
were preserved.

## Historical native verification

Status key: **Pass** = executed in this build and passed. **Not run** = not executed, reason given.

## Environment and what was run

| Item | Result |
|---|---|
| Docker Compose | **Not run.** `timeout 15 docker info` did not return a working engine (non-zero exit). Per the build rules the Docker engine was not restarted. `compose.yaml` parses as YAML (6 services). `docker compose config` and `up --build` were not executed. |
| Backend | Native: Python 3.11 venv, PostgreSQL 17 (Homebrew) on `127.0.0.1:55450`, API on `127.0.0.1:8226` with `DATABASE_URL` pointing at a native `p26` database. |
| Frontend | Native: `tsc --noEmit`, Vitest, `npm run build`, and Playwright against `vite preview` on `127.0.0.1:5226` proxying to the native API. |
| Vitest path | Vitest ran from a colon-free mirror copy under the project's scratch folder, because the workspace path contains a colon that breaks jsdom suites. |
| Azure OpenAI | **Not verified.** Azure was not reachable. Fixture mode only. |

## Backend (pytest, `backend/tests`, with `TEST_DATABASE_URL` set to a native `p26_test` database)

| Suite | Count | Result |
|---|---|---|
| unit (contracts, gates, orchestrator, providers) | 60 | Pass |
| contract (API routes, status codes, envelope, OpenAPI, schemas) | 18 | Pass |
| adversarial (injection, forged tenant, citation tampering, fabricated source) | 8 | Pass |
| integration (SQL store, idempotency, tenant scope; marker `db`) | 3 | Pass |
| **Total** | **89** | **89 passed, 0 failed** |

`ruff check app tests`: pass. Without `TEST_DATABASE_URL` the 3 `db` tests skip; they were run against Postgres here.

## Frontend

| Check | Result |
|---|---|
| `tsc --noEmit` | Pass |
| Vitest (format logic 8, quiz 3) | 11 passed, 0 failed |
| `npm run build` | Pass |
| Playwright (2 tests, Chromium, native stack) | 2 passed, 0 failed |

## Acceptance criteria (PRD section 12) mapped to tests

| Criterion | Evidence |
|---|---|
| Setup and execution from a clean checkout | README run path. Native steps executed here. Compose **Not run**. |
| API contracts and configuration are versioned | `test_contracts.py::test_every_handoff_carries_its_own_contract_version`, `test_api_contract.py::test_contracts_endpoint_publishes_five_json_schemas_and_stage_rules`, `api/openapi.json` |
| At least 10 positive, negative and boundary cases | `test_contracts.py` boundary and bounds tests, `test_gates.py` per-rule positive and negative cases |
| Authorization and tenant isolation | `test_api_contract.py::test_viewer_can_read_but_not_create`, `test_identity_in_body_must_match_the_credential`, `test_run_list_and_detail_are_scoped_to_the_tenant`, `test_audit_endpoint...`; `test_adversarial.py::test_forged_tenant_in_the_body_cannot_read_another_tenant` |
| Timeout, retry and unknown-outcome behaviour | `test_orchestrator.py`: `test_rate_limit_is_retried...`, `test_timeout_is_retried...`, `test_deadline_cancels...`, `test_unknown_remote_outcome...`, `test_attempt_limit_one...` |
| Traces and operational metrics are queryable | Run record `trace_id`, `GET /api/v1/runs/{id}/audit`, `GET /metrics` (operator only): `test_api_contract.py::test_audit_endpoint...`, `test_metrics_are_operator_only` |
| README covers architecture, run, test, security, troubleshooting | `README.md` sections |
| Known limitations documented | `README.md` "Known limitations", `docs/architecture.md` threat model |

## Handoff contract and validation gate tests (required)

| Requirement | Evidence |
|---|---|
| Handoff contract violations | `test_gates.py`: wrong contract version, extra fields, non-object input at `check_handoff`; `test_orchestrator.py::test_tampered_upstream_artifact_is_rejected_at_the_handoff` (stage never calls the model); `test_contracts.py` version and bounds |
| Validation gate pass and fail | `test_gates.py`: every semantic rule (unknown citation, unknown source, uncovered question, duplicate heading, verdict inconsistency, missing check, topic drift, malformed JSON); `test_orchestrator.py` gate repair and gate-failure stop |
| Gate does not echo untrusted values | `test_gates.py::test_schema_violation_message_names_fields_not_values`; `test_api_contract.py` 422 test |

## Screenshots (9, captured by Playwright from the running native stack)

`docs/screenshots/`: workbench.png, stage-inspector.png, gate-failure.png, run-history.png, knowledge-base.png,
code-explained.png, api-explorer.png, understanding.png, mobile.png.

Note: full-page captures show the fixed sidebar partway down the page; that is a capture artifact of
`position: fixed`, not a layout fault.

## Not verified (list)

1. Docker Compose: not run (engine did not respond). Compose build, health checks and the `test` profile are unexecuted.
2. Live Azure OpenAI: not called. The `azure_openai` adapter is unexecuted in this build.
3. Azure Bicep: not validated or deployed.
4. Load, latency percentiles, and cost benchmarks: not measured. No performance claims are made.
5. Docker-based container tests (`tests`, `ui-tests` profiles): not run.
6. Managed-identity token path in the Azure adapter: not exercised.
