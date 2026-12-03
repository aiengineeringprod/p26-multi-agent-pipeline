-- Schema of record for P26. The API also runs an idempotent CREATE TABLE IF NOT EXISTS
-- (SQLAlchemy create_all) at start-up, so this file and the ORM model must stay equivalent.
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    fingerprint     VARCHAR(64) NOT NULL,
    status          VARCHAR(24) NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT now(),
    record          JSONB NOT NULL,
    CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS ix_pipeline_runs_tenant_id ON pipeline_runs (tenant_id);
