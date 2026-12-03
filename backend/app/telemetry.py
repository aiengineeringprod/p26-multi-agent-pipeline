"""OpenTelemetry spans, Prometheus metrics and structured audit log lines.

Spans and log lines carry identifiers, stages and outcomes. They never carry prompt text,
model output or the brief's purpose field.
"""

import json
import logging
import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

tracer = trace.get_tracer("p26-multi-agent-pipeline", "1.0.0")
audit_log = logging.getLogger("p26.audit")

runs = Counter("p26_runs", "Terminal pipeline run outcomes", ["provider", "status"])
stage_outcomes = Counter("p26_stage_outcomes", "Stage outcomes", ["stage", "status"])
gate_results = Counter("p26_gate_results", "Validation gate results", ["stage", "result"])
retries = Counter("p26_stage_retries", "Attempts scheduled for retry", ["stage", "category"])
tokens = Counter("p26_tokens", "Tokens charged to the run budget", ["stage"])
run_latency = Histogram(
    "p26_run_duration_seconds",
    "End-to-end run latency, including stage retries",
    ["provider"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)


def configure_tracing() -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": "p26-multi-agent-pipeline"}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider


def audit(action: str, **fields: object) -> None:
    """One structured audit line. Field values must be identifiers or outcomes, never content."""
    audit_log.info(json.dumps({"action": action, **fields}, default=str, sort_keys=True))
