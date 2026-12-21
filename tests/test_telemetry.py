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
