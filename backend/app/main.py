import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .contracts import (
    PIPELINE_CONTRACT_VERSION,
    AuditEvent,
    DomainError,
    ErrorResponse,
    PipelineRun,
    Principal,
    RunRequest,
)
from .providers import build_providers
from .service import PipelineService, contracts_document
from .store import MemoryRunStore, SqlRunStore
from .telemetry import configure_tracing

logger = logging.getLogger("p26")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)

SOURCE_MODULES = {
    "contracts": "contracts.py",
    "gates": "gates.py",
    "orchestrator": "orchestrator.py",
    "service": "service.py",
    "store": "store.py",
    "providers": "providers.py",
    "corpus": "corpus.py",
    "base": "agents/base.py",
    "planner": "agents/planner.py",
    "researcher": "agents/researcher.py",
    "writer": "agents/writer.py",
    "reviewer": "agents/reviewer.py",
    "main": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$")]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        store = SqlRunStore(configured.database_url) if configured.database_url else MemoryRunStore()
        app.state.settings = configured
        app.state.store = store
        app.state.providers = build_providers(configured)
        app.state.service = PipelineService(store, app.state.providers, configured)
        tracing = configure_tracing()
        try:
            await store.initialize()
            yield
        finally:
            await store.close()
            for provider in app.state.providers.values():
                if hasattr(provider, "aclose"):
                    await provider.aclose()
            tracing.shutdown()

    app = FastAPI(
        title="P26 | Multi-Agent Pipeline",
        version="1.0.0",
        description=(
            "Run a research brief through four specialist agents: planner, researcher, writer and "
            "reviewer. Each stage consumes and produces a versioned, typed handoff contract, and a "
            "validation gate checks every output before the next stage may use it. Failed gates are "
            "retried with repair notes up to a bounded attempt limit. Runs share one deadline and one "
            "token budget. All operations require X-API-Key. Viewer credentials read; engineer and "
            "operator credentials create runs. The fixture provider is deterministic and offline."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 500, 503)},
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {"name": "Runs", "description": "Create, read and audit pipeline runs."},
            {
                "name": "Contracts",
                "description": "Versioned handoff schemas, stages, scenarios and error codes.",
            },
            {"name": "Knowledge", "description": "Allowlisted learning source."},
            {"name": "Session", "description": "Authenticated identity."},
            {"name": "Operations", "description": "Health, readiness and metrics."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content=ErrorResponse(
                error={"code": code, "message": message},
                request_id=getattr(request.state, "request_id", str(uuid4())),
            ).model_dump(),
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request input: briefs and purposes are user content.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0", "contract": PIPELINE_CONTRACT_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Store readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            await request.app.state.store.ready()
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity")
    async def session(principal: Identity) -> Principal:
        return principal

    @app.get(
        "/api/v1/contracts",
        tags=["Contracts"],
        summary="Handoff JSON Schemas, stage gate rules, scenarios and error codes",
        description="Every handoff contract is published as JSON Schema so a caller can validate payloads itself.",
    )
    async def contracts(principal: Identity) -> dict:
        return contracts_document()

    @app.get("/metrics", tags=["Operations"], summary="Operator-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != "operator":
            raise DomainError(403, "OPERATOR_REQUIRED", "Metrics require an operator credential")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.post(
        "/api/v1/runs",
        response_model=PipelineRun,
        status_code=201,
        tags=["Runs"],
        summary="Run the four-stage pipeline on a brief",
        description=(
            "Runs planner, researcher, writer and reviewer in sequence. Each stage output must pass its "
            "validation gate before the next stage may use it. Returns 201 with the full run record, "
            "including failed or stopped runs (status gate_failed, timed_out, unknown_outcome). Returns "
            "200 with the stored record when the same Idempotency-Key and payload are replayed. Returns "
            "409 when the key is reused with a different payload, and 429 when the run capacity is full."
        ),
        responses={201: {"description": "Run recorded with its stage records, artifacts and verdict"}},
    )
    async def create_run(
        body: RunRequest,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: IdempotencyKey,
    ) -> PipelineRun:
        run, created = await request.app.state.service.submit(body, principal, idempotency_key)
        if not created:
            response.status_code = 200
            response.headers["Location"] = f"/api/v1/runs/{run.id}"
        return run

    @app.get(
        "/api/v1/runs",
        response_model=list[PipelineRun],
        tags=["Runs"],
        summary="Latest 50 runs in the authenticated tenant",
    )
    async def list_runs(request: Request, principal: Identity) -> list[PipelineRun]:
        return await request.app.state.service.list(principal)

    @app.get(
        "/api/v1/runs/{run_id}",
        response_model=PipelineRun,
        tags=["Runs"],
        summary="One run with stage inputs, outputs, gates, attempts and artifacts",
    )
    async def get_run(run_id: UUID, request: Request, principal: Identity) -> PipelineRun:
        return await request.app.state.service.get(run_id, principal)

    @app.get(
        "/api/v1/runs/{run_id}/audit",
        response_model=list[AuditEvent],
        tags=["Runs"],
        summary="Structured audit events for one run",
    )
    async def run_audit(run_id: UUID, request: Request, principal: Identity) -> list[AuditEvent]:
        run = await request.app.state.service.get(run_id, principal)
        return run.audit

    @app.get("/api/v1/code/{module}", tags=["Knowledge"], summary="Allowlisted learning source")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        if module not in SOURCE_MODULES:
            raise DomainError(404, "MODULE_NOT_FOUND", f"Choose one of: {', '.join(SOURCE_MODULES)}")
        path = Path(__file__).parent / SOURCE_MODULES[module]
        return {"module": f"app/{SOURCE_MODULES[module]}", "source": path.read_text()}

    return app


app = create_app()
