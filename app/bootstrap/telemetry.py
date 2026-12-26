# L9-layer: chassis/adapter
"""FastAPI OpenTelemetry bootstrap adapter.

The concrete HTTP framework instrumentation belongs at the bootstrap chassis
boundary. Core telemetry callers retain their public ``setup_telemetry``
compatibility import, but this adapter owns the FastAPI type and the
FastAPI-specific instrumentor.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

import structlog
from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
    OTLPMetricExporter as HTTPMetricExporter,
)
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter as HTTPSpanExporter,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricExporter, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import OTELResourceDetector, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter

logger = structlog.get_logger(__name__)

_SDK_DISABLED_VALUES = frozenset({"1", "true", "yes"})
_DEFAULT_GRPC_ENDPOINT = "http://otel-collector:4317"
_HTTP_PROTOCOL = "http/protobuf"


def _sdk_disabled() -> bool:
    """True when the OpenTelemetry SDK disable flag is set."""
    return os.getenv("OTEL_SDK_DISABLED", "").strip().lower() in _SDK_DISABLED_VALUES


def _otlp_over_http(signal: str) -> bool:
    """Whether the deployment asked for OTLP over HTTP for this signal.

    l9-deploy names the collector's HTTP port together with this protocol (its ADR 0030).
    Without the variable EIE keeps sending gRPC, as the compose files here expect.
    """
    protocol = os.environ.get(f"OTEL_EXPORTER_OTLP_{signal}_PROTOCOL") or os.environ.get(
        "OTEL_EXPORTER_OTLP_PROTOCOL", ""
    )
    return protocol.strip().lower() == _HTTP_PROTOCOL


def _resource(service_name: str | None) -> Resource:
    """This process's identity: what the deployment declares wins over EIE's own defaults."""
    declared: Mapping[str, object] = OTELResourceDetector().detect().attributes
    defaults = {
        "service.name": "enrichment-engine",
        "service.version": os.getenv("VERSION", "unknown"),
    }
    if "deployment.environment.name" not in declared:
        defaults["deployment.environment"] = os.getenv("ENVIRONMENT", "development")
    own = {key: value for key, value in defaults.items() if key not in declared}
    if service_name:
        own["service.name"] = service_name
    return Resource.create(own)


def setup_telemetry(app: FastAPI, service_name: str | None = None) -> None:
    """Configure OpenTelemetry at the FastAPI composition boundary.

    Sets up distributed tracing, metrics collection, and context propagation
    across service boundaries. Instruments HTTPX and Redis clients automatically.

    ``OTEL_SDK_DISABLED`` skips exporter and instrumentor setup so a process
    with no collector does not start OTLP exporter threads.
    """
    if _sdk_disabled():
        logger.info("otel_disabled", reason="OTEL_SDK_DISABLED")
        return

    resource = _resource(service_name)

    _setup_tracing(resource)
    _setup_metrics(resource)

    FastAPIInstrumentor.instrument_app(app)
    HTTPXClientInstrumentor().instrument()

    try:
        RedisInstrumentor().instrument()
    except Exception as exc:
        logger.warning("Redis instrumentation skipped: %s", exc)

    logger.info(
        "otel_initialized",
        service=resource.attributes.get("service.name"),
        version=resource.attributes.get("service.version"),
        endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", _DEFAULT_GRPC_ENDPOINT),
        traces="http" if _otlp_over_http("TRACES") else "grpc",
        metrics="http" if _otlp_over_http("METRICS") else "grpc",
    )


def _setup_tracing(resource: Resource) -> None:
    """Configure distributed tracing with an OTLP exporter."""
    exporter: SpanExporter
    if _otlp_over_http("TRACES"):
        # The endpoint, headers and timeout are OpenTelemetry's own variables.
        exporter = HTTPSpanExporter()
    else:
        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", _DEFAULT_GRPC_ENDPOINT)
        exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(tracer_provider)


def _setup_metrics(resource: Resource) -> None:
    """Configure metrics with a 60-second OTLP export interval."""
    exporter: MetricExporter
    if _otlp_over_http("METRICS"):
        exporter = HTTPMetricExporter()
    else:
        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", _DEFAULT_GRPC_ENDPOINT)
        exporter = OTLPMetricExporter(endpoint=endpoint, insecure=True)
    metric_reader = PeriodicExportingMetricReader(exporter, export_interval_millis=60_000)
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)
