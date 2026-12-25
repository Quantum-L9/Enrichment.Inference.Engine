"""Tests for bootstrap telemetry setup and its core compatibility export."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI

otel_available = pytest.importorskip("opentelemetry", reason="opentelemetry not installed")


@pytest.fixture(autouse=True)
def _enable_otel_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests exercise setup_telemetry; the session default disables the SDK."""
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)


class TestSetupTelemetry:
    @patch.dict(
        "os.environ",
        {
            "OTEL_SERVICE_NAME": "test-enrichment",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4317",
            "ENVIRONMENT": "test",
            "VERSION": "0.1.0-test",
        },
    )
    def test_setup_instruments_app(self) -> None:
        with (
            patch("app.bootstrap.telemetry.FastAPIInstrumentor") as mock_fastapi,
            patch("app.bootstrap.telemetry.HTTPXClientInstrumentor"),
            patch("app.bootstrap.telemetry.RedisInstrumentor"),
            patch("app.bootstrap.telemetry.TracerProvider"),
            patch("app.bootstrap.telemetry.MeterProvider"),
            patch("app.bootstrap.telemetry.trace") as mock_trace,
            patch("app.bootstrap.telemetry.metrics") as mock_metrics,
        ):
            from app.core.telemetry import setup_telemetry

            app = FastAPI()
            setup_telemetry(app)

            mock_fastapi.instrument_app.assert_called_once_with(app)
            mock_trace.set_tracer_provider.assert_called_once()
            mock_metrics.set_meter_provider.assert_called_once()

    @patch.dict("os.environ", {}, clear=True)
    def test_redis_instrumentation_failure_is_non_fatal(self) -> None:
        with (
            patch("app.bootstrap.telemetry.FastAPIInstrumentor") as mock_fastapi,
            patch("app.bootstrap.telemetry.HTTPXClientInstrumentor"),
            patch("app.bootstrap.telemetry.RedisInstrumentor") as mock_redis,
            patch("app.bootstrap.telemetry.TracerProvider"),
            patch("app.bootstrap.telemetry.MeterProvider"),
            patch("app.bootstrap.telemetry.trace"),
            patch("app.bootstrap.telemetry.metrics"),
        ):
            from app.core.telemetry import setup_telemetry

            mock_redis.return_value.instrument.side_effect = RuntimeError("no redis")
            app = FastAPI()
            setup_telemetry(app)
            mock_fastapi.instrument_app.assert_called_once()

    def test_sdk_disabled_skips_exporters_and_instrumentors(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
        with (
            patch("app.bootstrap.telemetry.FastAPIInstrumentor") as mock_fastapi,
            patch("app.bootstrap.telemetry.HTTPXClientInstrumentor") as mock_httpx,
            patch("app.bootstrap.telemetry.RedisInstrumentor") as mock_redis,
            patch("app.bootstrap.telemetry.OTLPSpanExporter") as mock_span,
            patch("app.bootstrap.telemetry.OTLPMetricExporter") as mock_metric,
        ):
            from app.core.telemetry import setup_telemetry

            setup_telemetry(FastAPI())
            mock_fastapi.instrument_app.assert_not_called()
            mock_httpx.assert_not_called()
            mock_redis.assert_not_called()
            mock_span.assert_not_called()
            mock_metric.assert_not_called()


#: What l9-deploy renders into every release (its ADR 0030).
DEPLOYED = {
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://otel-collector:4318",
    "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
    "OTEL_SERVICE_NAME": "enrichment-inference-engine",
    "OTEL_RESOURCE_ATTRIBUTES": (
        "service.version=3.1.2,deployment.environment.name=production,vcs.ref.head.revision=abc123"
    ),
}


class TestDeploymentDecides:
    """The address, the protocol and the identity come from the deployment."""

    @patch.dict("os.environ", DEPLOYED, clear=True)
    def test_http_is_used_where_the_deployment_names_it(self) -> None:
        from app.bootstrap import telemetry

        with (
            patch.object(telemetry, "OTLPSpanExporter") as grpc_spans,
            patch.object(telemetry, "OTLPMetricExporter") as grpc_metrics,
            patch.object(telemetry, "BatchSpanProcessor") as spans,
            patch.object(telemetry, "PeriodicExportingMetricReader") as reader,
            patch.object(telemetry, "TracerProvider"),
            patch.object(telemetry, "MeterProvider"),
            patch.object(telemetry, "trace"),
            patch.object(telemetry, "metrics"),
        ):
            resource = telemetry._resource(None)
            telemetry._setup_tracing(resource)
            telemetry._setup_metrics(resource)

        grpc_spans.assert_not_called()
        grpc_metrics.assert_not_called()
        (span_exporter,) = spans.call_args.args
        (metric_exporter,) = reader.call_args.args
        assert span_exporter._endpoint == "http://otel-collector:4318/v1/traces"
        assert metric_exporter._endpoint == "http://otel-collector:4318/v1/metrics"

    @pytest.mark.parametrize("protocol", [{}, {"OTEL_EXPORTER_OTLP_PROTOCOL": "grpc"}])
    def test_grpc_stays_the_default(self, protocol: dict[str, str]) -> None:
        from app.bootstrap import telemetry

        with (
            patch.dict("os.environ", protocol, clear=True),
            patch.object(telemetry, "OTLPSpanExporter") as grpc_spans,
            patch.object(telemetry, "HTTPSpanExporter") as http_spans,
            patch.object(telemetry, "BatchSpanProcessor"),
            patch.object(telemetry, "TracerProvider"),
            patch.object(telemetry, "trace"),
        ):
            telemetry._setup_tracing(telemetry._resource(None))
        grpc_spans.assert_called_once_with(endpoint="http://otel-collector:4317", insecure=True)
        http_spans.assert_not_called()

    @patch.dict(
        "os.environ", {**DEPLOYED, "VERSION": "stale", "ENVIRONMENT": "development"}, clear=True
    )
    def test_the_declared_identity_wins(self) -> None:
        from app.bootstrap.telemetry import _resource

        attributes = _resource(None).attributes
        assert attributes["service.name"] == "enrichment-inference-engine"
        assert attributes["service.version"] == "3.1.2"
        assert attributes["deployment.environment.name"] == "production"
        assert attributes["vcs.ref.head.revision"] == "abc123"
        assert "deployment.environment" not in attributes

    @patch.dict("os.environ", {"VERSION": "1.2.3", "ENVIRONMENT": "test"}, clear=True)
    def test_without_a_deployment_the_defaults_name_the_process(self) -> None:
        from app.bootstrap.telemetry import _resource

        attributes = _resource(None).attributes
        assert attributes["service.name"] == "enrichment-engine"
        assert attributes["service.version"] == "1.2.3"
        assert attributes["deployment.environment"] == "test"
