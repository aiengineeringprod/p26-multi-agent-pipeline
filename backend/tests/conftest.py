import pytest
from fastapi.testclient import TestClient
from support import settings

from app.main import create_app


@pytest.fixture
def client():
    with TestClient(create_app(settings())) as test_client:
        yield test_client


@pytest.fixture
def capacity_client():
    with TestClient(create_app(settings(max_active_runs=0))) as test_client:
        yield test_client
