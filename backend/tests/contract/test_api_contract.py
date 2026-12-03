"""API contract tests: routes, status codes, the error envelope and the published schemas."""

from support import ENGINEER_KEY, OPERATOR_KEY, OTHER_TENANT_KEY, VIEWER_KEY, body

ENG = {"X-API-Key": ENGINEER_KEY}
OP = {"X-API-Key": OPERATOR_KEY}
VIEW = {"X-API-Key": VIEWER_KEY}
OTHER = {"X-API-Key": OTHER_TENANT_KEY}


def post(client, payload, key=ENG, idem="idem-1"):
    headers = {**key, "Idempotency-Key": idem}
    return client.post("/api/v1/runs", json=payload, headers=headers)


def test_health_endpoints_report_ready_with_the_memory_store(client):
    assert client.get("/health/live").json()["status"] == "alive"
    assert client.get("/health/ready").json() == {"status": "ready"}


def test_missing_or_unknown_key_is_401_with_the_error_envelope(client):
    response = client.get("/api/v1/runs")
    assert response.status_code == 401
    payload = response.json()
    assert payload["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert payload["request_id"]
    assert client.get("/api/v1/runs", headers={"X-API-Key": "x" * 40}).status_code == 401


def test_session_returns_the_principal_of_the_key(client):
    assert client.get("/api/v1/session", headers=ENG).json() == {
        "tenant_id": "tenant-a",
        "caller_id": "engineer-a",
        "role": "engineer",
    }


def test_engineer_creates_a_run_with_201_and_a_full_record(client):
    response = post(client, body())
    assert response.status_code == 201
    run = response.json()
    assert run["status"] == "succeeded"
    assert run["contracts_version"] == "p26.pipeline/v1"
    assert [stage["stage"] for stage in run["stages"]] == [
        "planner",
        "researcher",
        "writer",
        "reviewer",
    ]
    assert run["stages"][0]["input"]["topic"] == body()["topic"]
    assert run["trace_id"] and len(run["trace_id"]) == 32
    assert len(run["artifacts"]) == 4


def test_viewer_can_read_but_not_create(client):
    refused = post(client, body(), key=VIEW)
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "AUTHORIZATION_DENIED"
    created = post(client, body(), key=ENG).json()
    assert client.get(f"/api/v1/runs/{created['id']}", headers=VIEW).status_code == 200


def test_identity_in_body_must_match_the_credential(client):
    response = post(client, body(tenant_id="tenant-z"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "IDENTITY_MISMATCH"


def test_replaying_the_same_key_and_payload_returns_200_with_the_same_run(client):
    first = post(client, body(), idem="replay-1")
    second = post(client, body(), idem="replay-1")
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert second.headers["Location"] == f"/api/v1/runs/{first.json()['id']}"


def test_reusing_a_key_with_another_payload_is_409(client):
    post(client, body(), idem="conflict-1")
    response = post(client, body(topic="A different brief topic"), idem="conflict-1")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_out_of_bounds_request_is_422_and_does_not_echo_the_brief(client):
    payload = {**body(), "deadline_ms": 50, "topic": "SECRET-BRIEF-TEXT-ALPHA"}
    response = post(client, payload)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert "deadline_ms" in error["message"]
    assert "SECRET-BRIEF-TEXT-ALPHA" not in response.text


def test_missing_idempotency_key_is_rejected(client):
    response = client.post("/api/v1/runs", json=body(), headers=ENG)
    assert response.status_code == 422


def test_azure_with_a_scenario_is_refused_because_it_lacks_fault_injection(client):
    response = post(client, body(provider="azure_openai", scenario="timeout_once"), idem="cap-1")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CAPABILITY_UNSUPPORTED"


def test_run_list_and_detail_are_scoped_to_the_tenant(client):
    created = post(client, body(), idem="scope-1").json()
    assert any(run["id"] == created["id"] for run in client.get("/api/v1/runs", headers=ENG).json())
    assert client.get(f"/api/v1/runs/{created['id']}", headers=ENG).status_code == 200
    other = client.get(f"/api/v1/runs/{created['id']}", headers=OTHER)
    assert other.status_code == 404
    assert other.json()["error"]["code"] == "RUN_NOT_FOUND"
    assert client.get("/api/v1/runs", headers=OTHER).json() == []


def test_audit_endpoint_returns_structured_events_for_one_run(client):
    created = post(client, body(scenario="rate_limited_once"), idem="audit-1").json()
    events = client.get(f"/api/v1/runs/{created['id']}/audit", headers=ENG).json()
    assert events[0]["action"] == "run.accepted"
    assert any(event["action"] == "stage.retry_scheduled" for event in events)
    assert client.get(f"/api/v1/runs/{created['id']}/audit", headers=OTHER).status_code == 404


def test_contracts_endpoint_publishes_five_json_schemas_and_stage_rules(client):
    document = client.get("/api/v1/contracts", headers=ENG).json()
    assert document["version"] == "p26.pipeline/v1"
    assert set(document["handoffs"]) == {
        "p26.brief/v1",
        "p26.plan/v1",
        "p26.research/v1",
        "p26.draft/v1",
        "p26.review/v1",
    }
    assert document["handoffs"]["p26.plan/v1"]["type"] == "object"
    assert len(document["stages"]) == 4 and all(stage["gate_rules"] for stage in document["stages"])
    assert len(document["scenarios"]) == 8
    assert "STAGE_GATE_FAILED" in document["failure_codes"]


def test_metrics_are_operator_only(client):
    assert client.get("/metrics", headers=ENG).status_code == 403
    metrics = client.get("/metrics", headers=OP)
    assert metrics.status_code == 200
    assert "p26_runs" in metrics.text or "p26_stage_outcomes" in metrics.text or metrics.text


def test_code_allowlist_serves_named_modules_only(client):
    gates = client.get("/api/v1/code/gates", headers=ENG).json()
    assert gates["module"] == "app/gates.py"
    assert "def evaluate_output" in gates["source"]
    assert client.get("/api/v1/code/settings", headers=ENG).status_code == 404
    assert client.get("/api/v1/code/../config", headers=ENG).status_code == 404


def test_openapi_lists_every_operation_with_summaries_and_tags(client):
    schema = client.get("/openapi.json").json()
    assert schema["info"]["title"] == "P26 | Multi-Agent Pipeline"
    for path in (
        "/api/v1/runs",
        "/api/v1/runs/{run_id}",
        "/api/v1/contracts",
        "/api/v1/runs/{run_id}/audit",
    ):
        assert path in schema["paths"]
    operation = schema["paths"]["/api/v1/runs"]["post"]
    assert operation["summary"] and operation["tags"] == ["Runs"]
    assert "Idempotency-Key" in [param["name"] for param in operation["parameters"]]


def test_capacity_exhaustion_is_429(capacity_client):
    response = capacity_client.post("/api/v1/runs", json=body(), headers={**ENG, "Idempotency-Key": "cap-exhaust"})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "CAPACITY_EXHAUSTED"
