"""Shared fixtures for the test suites: principals, settings and request builders."""

from app.config import Settings
from app.contracts import Principal, RunRequest

ENGINEER_KEY = "engineer-key-0123456789abcdefghij"
OPERATOR_KEY = "operator-key-0123456789abcdefghij"
VIEWER_KEY = "viewer-key-0123456789abcdefghijkl"
OTHER_TENANT_KEY = "other-tenant-key-0123456789abcdef"

PRINCIPALS = {
    ENGINEER_KEY: Principal(tenant_id="tenant-a", caller_id="engineer-a", role="engineer"),
    OPERATOR_KEY: Principal(tenant_id="tenant-a", caller_id="operator-a", role="operator"),
    VIEWER_KEY: Principal(tenant_id="tenant-a", caller_id="viewer-a", role="viewer"),
    OTHER_TENANT_KEY: Principal(tenant_id="tenant-b", caller_id="engineer-b", role="engineer"),
}
TOPIC = "Multi-agent handoff contracts"
PURPOSE = "Brief the team on handoffs"


def settings(**overrides) -> Settings:
    values: dict = {
        "auth_keys": PRINCIPALS,
        "backoff_base_seconds": 0.0,
        "backoff_cap_seconds": 0.0,
    }
    values.update(overrides)
    return Settings(**values)


def request(**changes) -> RunRequest:
    values: dict = {
        "tenant_id": "tenant-a",
        "caller_id": "engineer-a",
        "purpose": PURPOSE,
        "topic": TOPIC,
        "deadline_ms": 5000,
    }
    values.update(changes)
    return RunRequest(**values)


def body(**changes) -> dict:
    return request(**changes).model_dump(mode="json")
