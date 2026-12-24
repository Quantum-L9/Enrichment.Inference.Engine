"""Readiness fails while the node cannot finish an enrichment.

``GET /api/v1/ready`` used to answer 200 with PostgreSQL stopped and with no key
for the selected provider. The registration, domain registry and graph-leg
checks are satisfied in every case here, so a dependency is the only thing that
can withhold readiness.
"""

from __future__ import annotations

import asyncio
import time
import tomllib
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from app import main as main_module
from app.core.config import Settings, get_settings
from app.services import pg_store, readiness

ROOT = Path(__file__).resolve().parents[2]


class _Database:
    """Stands in for PostgreSQL behind ``pg_store.get_session``."""

    def __init__(self) -> None:
        self.queries = 0
        self.error: Exception | None = None
        self.hang = False

    @asynccontextmanager
    async def session(self) -> AsyncIterator[Any]:
        yield SimpleNamespace(execute=self._execute)

    async def _execute(self, _statement: Any) -> None:
        self.queries += 1
        if self.hang:
            await asyncio.sleep(30)
        if self.error is not None:
            raise self.error


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> _Database:
    fake = _Database()
    monkeypatch.setattr(pg_store, "get_session", fake.session)
    return fake


@pytest.fixture(autouse=True)
def _ready_otherwise(monkeypatch: pytest.MonkeyPatch, database: _Database) -> Iterator[None]:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setattr(readiness, "_checked", None)
    monkeypatch.setattr(main_module, "_idem", None)
    monkeypatch.setenv("GATE_REGISTRATION_ENABLED", "false")
    monkeypatch.setenv("GATE_URL", "http://gate.test:8080")
    monkeypatch.setenv("L9_ENRICHMENT_PROVIDER", "perplexity")
    monkeypatch.setenv("PERPLEXITY_API_KEY", "test-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _probe(path: str = main_module.READINESS_ENDPOINT) -> tuple[int, dict[str, Any], list[Any]]:
    get_settings.cache_clear()
    with capture_logs() as logs:
        response = TestClient(main_module.app).get(path)
    reasons = [e["reasons"] for e in logs if e["event"] == "readiness_dependency_missing"]
    return response.status_code, response.json(), reasons


def test_database_and_provider_key_present_is_ready() -> None:
    status, body, reasons = _probe()
    assert (status, body["ready"], reasons) == (200, True, [])


def test_database_down_is_not_ready_and_says_why(database: _Database) -> None:
    database.error = ConnectionRefusedError("connection refused")
    status, body, reasons = _probe()
    assert status == 503
    assert reasons == [[readiness.DATABASE_UNREACHABLE]]
    # The response schema is closed: no new member carries the reason.
    assert body == {
        "ready": False,
        "status": "not_ready",
        "gate_registration": "disabled",
        "version": main_module.NODE_VERSION,
    }


def test_readiness_reports_the_released_version(database: _Database) -> None:
    """The deploy probe reads this route; its answer names the release, ready or not."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert _probe()[1]["version"] == project["version"]
    database.error = ConnectionRefusedError("connection refused")
    readiness._checked = None
    status, body, _ = _probe()
    assert (status, body["version"]) == (503, project["version"])


def test_liveness_ignores_the_database(database: _Database) -> None:
    """A database outage must not become a restart loop."""
    database.error = ConnectionRefusedError("connection refused")
    assert _probe(main_module.HEALTH_ENDPOINT)[0] == 200


def test_a_hung_database_answers_within_the_cap(
    monkeypatch: pytest.MonkeyPatch, database: _Database
) -> None:
    assert readiness.CHECK_TIMEOUT_SECONDS == 2.0
    monkeypatch.setattr(readiness, "CHECK_TIMEOUT_SECONDS", 0.1)
    database.hang = True
    started = time.monotonic()
    assert _probe()[0] == 503
    assert time.monotonic() - started < 2.0


def test_an_engine_that_was_never_started_is_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()  # the real get_session
    monkeypatch.setattr(pg_store, "_session_factory", None)
    monkeypatch.setattr(readiness, "_checked", None)
    assert asyncio.run(readiness.database_reachable(None)) is False


async def test_a_burst_of_probes_costs_one_query(
    monkeypatch: pytest.MonkeyPatch, database: _Database
) -> None:
    monkeypatch.setattr(readiness, "_lock", asyncio.Lock())
    answers = await asyncio.gather(*[readiness.database_reachable(None) for _ in range(20)])
    assert answers == [True] * 20
    assert database.queries == 1

    monkeypatch.setattr(readiness, "CACHE_SECONDS", 0.0)
    database.error = ConnectionRefusedError("down")
    assert await readiness.database_reachable(None) is False, "a stale answer is checked again"
    database.error = None
    assert await readiness.database_reachable(None) is True, "readiness returns by itself"


@pytest.mark.parametrize(
    ("provider", "key_name"),
    [
        ("perplexity", "PERPLEXITY_API_KEY"),
        ("openai", "OPENAI_API_KEY"),
        ("anthropic", "ANTHROPIC_API_KEY"),
        ("deepseek_pro", "DEEPSEEK_API_KEY"),
    ],
)
def test_the_selected_provider_needs_its_own_key(
    monkeypatch: pytest.MonkeyPatch, provider: str, key_name: str
) -> None:
    monkeypatch.setenv("L9_ENRICHMENT_PROVIDER", provider)
    monkeypatch.setenv(key_name, "")
    status, _, reasons = _probe()
    assert (status, reasons) == (503, [[readiness.PROVIDER_KEY_MISSING]])

    monkeypatch.setenv(key_name, "test-key")
    assert _probe()[0] == 200


def test_the_deterministic_source_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("L9_ENVIRONMENT", "test")
    monkeypatch.setenv("L9_ENRICHMENT_PROVIDER", "deterministic")
    monkeypatch.setenv("PERPLEXITY_API_KEY", "")
    assert _probe()[0] == 200


def test_redis_down_is_logged_and_withholds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def ping() -> None:
        raise ConnectionError("redis down")

    monkeypatch.setattr(main_module, "_idem", SimpleNamespace(client=SimpleNamespace(ping=ping)))
    get_settings.cache_clear()
    with capture_logs() as logs:
        response = TestClient(main_module.app).get(main_module.READINESS_ENDPOINT)
    assert response.status_code == 200
    unreachable = [e for e in logs if e["event"] == "readiness_dependency_unreachable"]
    assert [(e["dependency"], e["error_type"]) for e in unreachable] == [
        ("redis", "ConnectionError")
    ]
