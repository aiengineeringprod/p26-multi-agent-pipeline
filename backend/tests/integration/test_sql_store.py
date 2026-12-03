"""Database-backed store tests. Run with TEST_DATABASE_URL pointing at a disposable database."""

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.contracts import DomainError, PipelineRun
from app.store import SqlRunStore

pytestmark = pytest.mark.db

URL = os.getenv("TEST_DATABASE_URL", "")
if URL and "p26_test" not in URL:
    raise RuntimeError("TEST_DATABASE_URL must name a database whose name starts with p26_test")


def make_run(tenant: str, key: str, fingerprint: str = "f" * 64) -> PipelineRun:
    return PipelineRun(
        id=uuid4(),
        tenant_id=tenant,
        caller_id="engineer",
        idempotency_key=key,
        fingerprint=fingerprint,
        purpose="Integration purpose text",
        topic="Integration topic",
        provider="fixture",
        scenario="happy",
        status="in_progress",
        limits={"deadline_ms": 5000, "max_stage_attempts": 2, "token_budget": 20000},
        created_at=datetime.now(UTC),
    )


@pytest.fixture
async def store():
    if not URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    sql = SqlRunStore(URL)
    await sql.initialize()
    try:
        yield sql
    finally:
        await sql.close()


async def test_begin_is_idempotent_per_tenant_and_key(store):
    first = make_run("tenant-db-a", f"key-{uuid4()}")
    stored, created = await store.begin(first)
    assert created and stored.id == first.id
    replay, created_again = await store.begin(make_run("tenant-db-a", first.idempotency_key))
    assert not created_again and replay.id == first.id


async def test_finish_round_trips_and_reads_are_tenant_scoped(store):
    run = make_run("tenant-db-b", f"key-{uuid4()}")
    await store.begin(run)
    run.status = "succeeded"
    await store.finish(run)
    loaded = await store.get(run.id, "tenant-db-b")
    assert loaded.status == "succeeded"
    with pytest.raises(DomainError) as caught:
        await store.get(run.id, "tenant-other")
    assert caught.value.code == "RUN_NOT_FOUND"
    assert [item.id for item in await store.list("tenant-db-b")][0] == run.id


async def test_same_key_in_another_tenant_is_a_separate_record(store):
    key = f"shared-{uuid4()}"
    _, first = await store.begin(make_run("tenant-db-c", key))
    _, second = await store.begin(make_run("tenant-db-d", key))
    assert first and second
