"""Durable run records. Two backends with one interface.

* SqlRunStore: PostgreSQL via SQLAlchemy async. A unique (tenant, idempotency key) constraint makes
  replay safe. Prompts are not stored, only the brief fields needed to explain a run.
* MemoryRunStore: process-local, used by unit tests and by the offline demo when no database URL
  is configured.

Both return the existing record on a repeated key. The service compares fingerprints and decides
between replay (200) and conflict (409).
"""
from __future__ import annotations  # defers annotations: a class in this module defines a method named list

from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import DateTime, String, UniqueConstraint, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .contracts import DomainError, PipelineRun


class RunStore(Protocol):
    async def initialize(self) -> None: ...
    async def ready(self) -> None: ...
    async def close(self) -> None: ...
    async def begin(self, run: PipelineRun) -> tuple[PipelineRun, bool]: ...
    async def finish(self, run: PipelineRun) -> None: ...
    async def get(self, run_id: UUID, tenant_id: str) -> PipelineRun: ...
    async def list(self, tenant_id: str) -> list[PipelineRun]: ...


class MemoryRunStore:
    def __init__(self) -> None:
        self._by_key: dict[tuple[str, str], PipelineRun] = {}
        self._by_id: dict[str, PipelineRun] = {}

    async def initialize(self) -> None:
        return None

    async def ready(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def begin(self, run: PipelineRun) -> tuple[PipelineRun, bool]:
        key = (run.tenant_id, run.idempotency_key)
        if key in self._by_key:
            return self._copy(self._by_key[key]), False
        self._by_key[key] = self._copy(run)
        self._by_id[str(run.id)] = self._by_key[key]
        return run, True

    async def finish(self, run: PipelineRun) -> None:
        self._by_key[(run.tenant_id, run.idempotency_key)] = self._copy(run)
        self._by_id[str(run.id)] = self._by_key[(run.tenant_id, run.idempotency_key)]

    async def get(self, run_id: UUID, tenant_id: str) -> PipelineRun:
        row = self._by_id.get(str(run_id))
        if row is None or row.tenant_id != tenant_id:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that id exists in this tenant")
        return self._copy(row)

    async def list(self, tenant_id: str) -> list[PipelineRun]:
        rows = [row for row in self._by_id.values() if row.tenant_id == tenant_id]
        rows.sort(key=lambda row: row.created_at, reverse=True)
        return [self._copy(row) for row in rows[:50]]

    @staticmethod
    def _copy(run: PipelineRun) -> PipelineRun:
        return PipelineRun.model_validate(run.model_dump(mode="json"))


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key", name="uq_run_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)


class SqlRunStore:
    def __init__(self, url: str) -> None:
        self.engine: AsyncEngine = create_async_engine(url, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def initialize(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def ready(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def close(self) -> None:
        await self.engine.dispose()

    @staticmethod
    def _row(run: PipelineRun) -> RunRow:
        return RunRow(
            id=str(run.id),
            tenant_id=run.tenant_id,
            idempotency_key=run.idempotency_key,
            fingerprint=run.fingerprint,
            status=run.status,
            created_at=run.created_at,
            record=run.model_dump(mode="json"),
        )

    async def begin(self, run: PipelineRun) -> tuple[PipelineRun, bool]:
        try:
            async with self.sessions() as session, session.begin():
                session.add(self._row(run))
            return run, True
        except IntegrityError:
            async with self.sessions() as session:
                existing = (
                    await session.execute(
                        select(RunRow).where(
                            RunRow.tenant_id == run.tenant_id,
                            RunRow.idempotency_key == run.idempotency_key,
                        )
                    )
                ).scalar_one()
                return PipelineRun.model_validate(existing.record), False

    async def finish(self, run: PipelineRun) -> None:
        async with self.sessions() as session, session.begin():
            row = await session.get(RunRow, str(run.id))
            if row is None:
                raise DomainError(500, "INTERNAL_FAILURE", "Run row missing at finish")
            row.status = run.status
            row.record = run.model_dump(mode="json")

    async def get(self, run_id: UUID, tenant_id: str) -> PipelineRun:
        async with self.sessions() as session:
            row = await session.get(RunRow, str(run_id))
            if row is None or row.tenant_id != tenant_id:
                raise DomainError(404, "RUN_NOT_FOUND", "No run with that id exists in this tenant")
            return PipelineRun.model_validate(row.record)

    async def list(self, tenant_id: str) -> list[PipelineRun]:
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    select(RunRow).where(RunRow.tenant_id == tenant_id).order_by(RunRow.created_at.desc()).limit(50)
                )
            ).scalars()
            return [PipelineRun.model_validate(row.record) for row in rows]
