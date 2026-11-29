"""OpenTelemetry gen_ai.* span instrumentation and Crucible JSONL exporter."""

from __future__ import annotations

import datetime
import json
import pathlib
import uuid
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


class ChassisTelemetry:
    """Emits gen_ai.* OpenTelemetry spans to OTLP/HTTP (Crucible) and local JSONL."""

    def __init__(self, otlp_endpoint: str, trace_jsonl_path: str) -> None:
        self.trace_jsonl_path = pathlib.Path(trace_jsonl_path)
        self.trace_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        resource = Resource.create({"service.name": "chassis-core"})
        provider = TracerProvider(resource=resource)
        if otlp_endpoint.strip():
            exporter = OTLPSpanExporter(endpoint=otlp_endpoint.strip())
            provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        self.tracer = trace.get_tracer("chassis.core")

    @contextmanager
    def span(
        self,
        *,
        name: str,
        tenant_id: str,
        workflow_id: str,
        node: str,
        harness_version: str,
        model: str = "chassis-offline-router",
        extra_attrs: dict[str, Any] | None = None,
    ):
        started = datetime.datetime.now(datetime.UTC)
        trace_id = uuid.uuid4().hex
        span_id = uuid.uuid4().hex[:16]
        attrs: dict[str, Any] = {
            "gen_ai.system": "chassis-model-gateway",
            "gen_ai.request.model": model,
            "gen_ai.usage.input_tokens": 0,
            "gen_ai.usage.output_tokens": 0,
            "chassis.tenant_id": tenant_id,
            "chassis.workflow_id": workflow_id,
            "chassis.node": node,
            "chassis.harness_version": harness_version,
            "chassis.policy_decision": "",
            "chassis.cost_usd": 0.0,
        }
        if extra_attrs:
            attrs.update(extra_attrs)

        with self.tracer.start_as_current_span(name) as otel_span:
            for k, v in attrs.items():
                otel_span.set_attribute(k, v)
            try:
                yield attrs
            finally:
                for k, v in attrs.items():
                    otel_span.set_attribute(k, v)
                ended = datetime.datetime.now(datetime.UTC)
                duration_ms = max(1, int((ended - started).total_seconds() * 1000))
                record = {
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "name": name,
                    "timestamp_utc": started.isoformat(),
                    "duration_ms": duration_ms,
                    "attributes": attrs,
                }
                try:
                    with self.trace_jsonl_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(record, default=str) + "\n")
                except OSError:
                    pass
