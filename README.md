# P26 | Multi-Agent Pipeline

## Run with Docker Compose (primary path)

```bash
cp .env.example .env            # then set P26_API_KEY and POSTGRES_PASSWORD (openssl rand -hex 32)
docker compose up --build -d
curl -s http://127.0.0.1:8226/health/ready
```

Open the UI at **http://127.0.0.1:5226**, connect with `P26_API_KEY` from `.env`, and press **Run pipeline**.
Swagger is at http://127.0.0.1:8226/docs and the raw spec at http://127.0.0.1:8226/openapi.json.

Run the test suites in containers with `docker compose --profile test run --rm tests` and
`docker compose --profile test run --rm ui-tests`.

> **Status of this build:** the Docker engine did not respond in the build environment, so
> `docker compose config` and `docker compose up` were **not run**. The stack was verified natively
> instead (see [docs/verification.md](docs/verification.md)).

## What it does

A research brief moves through four specialist agents. Each stage consumes one typed, versioned
handoff contract and produces the next. A **validation gate** checks every output before the next stage
may use it. Gate failures are retried with repair notes, up to a bounded attempt limit. All stages share
one run deadline and one token budget.

```text
brief -> [planner] -> p26.plan/v1 -> [researcher] -> p26.research/v1 -> [writer] -> p26.draft/v1
      -> [reviewer] -> p26.review/v1 -> verdict (succeeded | needs_revision)
each arrow: handoff check -> stage attempts (bounded) -> validation gate -> artifact
```

Run statuses: `succeeded`, `needs_revision`, `gate_failed`, `failed`, `timed_out`, `unknown_outcome`.

## Screenshots

| Pipeline with every gate passed | Gate repair in the researcher |
|---|---|
| ![Workbench](docs/screenshots/workbench.png) | ![Stage inspector](docs/screenshots/stage-inspector.png) |
| **Writer gate fails, later stages skipped** | **Run history** |
| ![Gate failure](docs/screenshots/gate-failure.png) | ![Run history](docs/screenshots/run-history.png) |
| **Knowledge Base** | **Code Explained** |
| ![Knowledge base](docs/screenshots/knowledge-base.png) | ![Code explained](docs/screenshots/code-explained.png) |
| **API Explorer** | **Check My Understanding** |
| ![API explorer](docs/screenshots/api-explorer.png) | ![Understanding](docs/screenshots/understanding.png) |
| **Phone width (390 px)** | |
| ![Mobile](docs/screenshots/mobile.png) | |

## Architecture

- `backend/app/contracts.py`: versioned handoff contracts (`extra=forbid`, literal `contract` field), run records, error codes.
- `backend/app/gates.py`: handoff check (input contract) and validation gate (JSON, typed contract, semantic rules).
- `backend/app/agents/`: one file per stage (`planner.py`, `researcher.py`, `writer.py`, `reviewer.py`) plus `base.py`.
- `backend/app/orchestrator.py`: LangGraph state graph and the shared `run_stage` loop (attempts, deadline, budget, repair).
- `backend/app/service.py`: role, identity, capability, capacity and idempotency checks; the contracts document.
- `backend/app/providers.py`: deterministic `fixture` provider (default) and `azure_openai` (LangChain, not verified live).
- `backend/app/store.py`: PostgreSQL run records with a tenant-scoped idempotency constraint, plus an in-memory store.
- `frontend/`: React + TypeScript + Vite UI, served by nginx, which proxies `/api` to the backend.

More detail: [docs/architecture.md](docs/architecture.md). Decision record: [docs/ADR/0001-typed-handoffs-and-gates.md](docs/ADR/0001-typed-handoffs-and-gates.md).

## Local run without Docker

```bash
cd backend && python3.11 -m venv .venv && . .venv/bin/activate && pip install '.[test]'
AUTH_KEYS='{"<your key>":{"tenant_id":"learning-lab","caller_id":"local-engineer","role":"operator"}}' \
DATABASE_URL=postgresql+asyncpg://user:pass@127.0.0.1:5432/p26 \
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8226
cd frontend && npm ci && npm run dev    # UI on 127.0.0.1:5173, proxies /api to 8226
```

Omit `DATABASE_URL` to use the in-memory store (runs are lost on restart).

## Tests

```bash
cd backend && PYTHONPATH=. python -m pytest -q                       # unit, contract, adversarial (+ db when TEST_DATABASE_URL is set)
cd frontend && npx tsc --noEmit && npm test && npm run build           # typecheck, Vitest, production build
cd frontend && P26_BASE_URL=http://127.0.0.1:5226 P26_API_KEY=... npm run test:e2e   # Playwright, writes screenshots
```

Vitest's jsdom suites need a path without `:`. This project lives under a path that contains a colon, so
the frontend tests were run from a colon-free copy (see docs/verification.md).

## Security and privacy

- X-API-Key maps to tenant, caller and role. Viewers read; engineers and operators create runs; only operators read `/metrics`.
- Tenant and caller in the body must match the credential (403 otherwise). Reads are tenant-scoped (404 across tenants).
- The brief is data. Injected instructions do not change gate or reviewer decisions.
- Citations are restricted to a pattern and to corpus-listed sources. Violation messages name fields, not values.
- Audit events and spans carry identifiers and outcomes, not prompt, brief or model text.
- Secrets live in `.env` (never committed). `.env.example` contains placeholders only.

## Troubleshooting

- `CAPABILITY_UNSUPPORTED` on a scenario: scenarios are fixture-only; set `provider` to `fixture`.
- `PROVIDER_NOT_CONFIGURED` for `azure_openai`: set `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT` (and a key, or managed identity).
- `CAPACITY_EXHAUSTED` (429): `max_active_runs` concurrent runs are in progress; retry later.
- `IDEMPOTENCY_CONFLICT` (409): the same `Idempotency-Key` was used with a different payload; use a new key.
- `/health/ready` returns 503: the database is unreachable; check `DATABASE_URL` and the `db` service.
- Frontend shows "Workspace disconnected": check that `P26_API_KEY` in `.env` matches the key the API was started with.

## Known limitations and deferred controls

- Azure OpenAI was **not** called. Fixture mode is the only verified provider. The fixture is not model inference.
- No retention or deletion job; run records are kept until removed by an operator (deferred).
- No human-approval workflow for `needs_revision`; the draft is kept for review, not acted on.
- Rate limiting is per process, not distributed. Capacity is enforced in memory per API instance.
- Azure Bicep (`deploy/azure/main.bicep`) is a template only; it was not deployed.
- No load test or latency benchmark is claimed.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p26
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
