"""
Integration test fixtures — Neo4j (service or testcontainer) + FastAPI test client.
Requires: pytest-asyncio, httpx; testcontainers[neo4j] only when NEO4J_TEST_URI is unset.
"""

import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tests.conftest import skip_or_fail_unavailable


@pytest.fixture(scope="session")
def neo4j_container():
    """Neo4j connection details: an existing instance, else a testcontainer.

    NEO4J_TEST_URI / NEO4J_TEST_USER / NEO4J_TEST_PASSWORD name an instance that is
    already running (CI's `integration` job service container). Otherwise a Neo4j 5
    Community testcontainer (no licence needed) is started. With neither available
    the fixture skips — or fails under EIE_REQUIRE_INTEGRATION=1.
    """
    uri = os.getenv("NEO4J_TEST_URI")
    if uri:
        yield {
            "uri": uri,
            "user": os.getenv("NEO4J_TEST_USER", "neo4j"),
            "password": os.getenv("NEO4J_TEST_PASSWORD", "l9-test-password"),
        }
        return
    try:
        from testcontainers.neo4j import Neo4jContainer
    except ImportError:
        skip_or_fail_unavailable("testcontainers not installed and NEO4J_TEST_URI not set")
        return
    with Neo4jContainer(image="neo4j:5") as container:
        yield {
            "uri": container.get_connection_url(),
            "user": "neo4j",
            "password": container.password,
        }


@pytest_asyncio.fixture
async def api_client():
    """AsyncClient pointed at FastAPI app."""
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="https://testserver",
        headers={"Authorization": "Bearer test-key"},
    ) as client:
        yield client


@pytest.fixture
def sample_enrich_payload():
    return {
        "entity_id": "test-entity-001",
        "entity_type": "facility",
        "domain": "plasticos",
        "fields": {
            "company_name": "Alpha Recyclers LLC",
            "materials_handled": ["HDPE", "LDPE"],
            "city": "Charlotte",
            "state": "NC",
        },
    }


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """DEEP-GUARD: keep only the integration test files a pull request changes.

    ci.yml `changed-integration` runs `pytest tests/integration` (one literal
    directory, which Core's expense judge reads as bounded) with
    L9_CHANGED_INTEGRATION set to the files `changed-select` chose
    (tools/changed_integration.py). Every other item is deselected, so the run
    is exactly the declared selection. Without the variable this hook does
    nothing: pg-integration and the deep plan collect as before. A set but
    empty selection keeps nothing, and pytest then fails on no tests run. A
    named file that collects no test refuses the run, so no selected file can
    go untested while the others pass.
    """
    raw = os.environ.get("L9_CHANGED_INTEGRATION")
    if raw is None:
        return
    wanted = set(raw.split())
    root = config.rootpath
    keep: list[pytest.Item] = []
    dropped: list[pytest.Item] = []
    for item in items:
        relative = item.path.relative_to(root).as_posix()
        (keep if relative in wanted else dropped).append(item)
    missing = wanted - {item.path.relative_to(root).as_posix() for item in keep}
    if missing:
        msg = f"L9_CHANGED_INTEGRATION names file(s) that collected no test: {sorted(missing)}"
        raise pytest.UsageError(msg)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep
