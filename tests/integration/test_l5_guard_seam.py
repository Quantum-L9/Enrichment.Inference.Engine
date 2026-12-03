"""Lane L5-GUARD seam tests: EIE's probe through a real Gate to a real CEG writes nothing.

One test per CEG state, each against real Gate, CEG and Neo4j processes:

* flags off: Gate's ``default`` configuration (every CEG sync flag at its
  shipped default, off). The probe ``[{}]`` is refused ``SyncRowRejectedError``
  before any Cypher; the tenant stays unproven.
* unmapped: Gate's ``two-writer`` flag set, but CEG's writer map
  (``SYNC_WRITER_NODE_PROVENANCE``) names only ``odoo-plasticos-sync``. CEG
  answers the probe with a v1 ack that refuses it ``writer_node_unmapped``; the
  tenant stays unproven.
* live: Gate's ``two-writer`` configuration (``harness.TWO_WRITER_CEG_FLAGS``,
  writer map ``{"odoo-plasticos-sync": "observed", "enrichment-engine":
  "enriched"}``). CEG answers with a v1 ack that refuses the probe row
  (``line_provenance_absent``), never ``writer_node_unmapped``; the tenant is live.

Each test asserts the probe's verdict and that CEG's node count in the tenant
database is unchanged by the probe (lane spec, Acceptance; M-L5GUARD-PROBE).

CEG's own witnesses of the same behaviour, on CEG main ``73bce660`` (CEG #637,
lane ``l-flagsoff-witness``, merged as ``cbe1f95c``), in
``tests/integration/test_plasticos_flag_matrix_witness.py``:

* p1  ``test_flags_off_identity_only_row_creates_a_bare_facility_today``
* p1b ``test_flags_off_identity_only_row_changes_nothing_on_an_existing_facility_today``
* p2  ``test_flags_off_row_without_facility_id_is_refused_and_writes_nothing_today``
* p2  ``test_writer_scoped_on_row_without_facility_id_is_acked_refused_and_writes_nothing_today``

The processes come from Constellation.Gate's seam harness
(``constellation-gate/tests/e2e/seam/harness.py``), imported read-only from the
sibling checkout as ``tests/integration/test_observed_relationship_producer.py``
does. The run's configuration is the harness's ``L9_SEAM_CONFIGURATION``;
each state runs under the configuration it belongs to, so a full run is one
pass per configuration (the Gate CTO's two-pass run). A state outside the
current pass is skipped with that reason, which is not an availability skip.
Without the sibling layout, a CEG ``.venv``, a disposable Neo4j
(``L9_SEAM_NEO4J_URI`` / ``L9_SEAM_NEO4J_PASSWORD``) or EIE's database
(``L9_SEAM_EIE_DATABASE_URL``) the module skips, and fails under
``EIE_REQUIRE_INTEGRATION=1``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor seam tests, CTO #470 seam directive)
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

from tests.conftest import skip_or_fail_unavailable

pytestmark = pytest.mark.integration

EIE_ROOT = Path(__file__).resolve().parents[2]
_SIBLINGS = EIE_ROOT.parent


def _path_env(name: str, default: Path) -> Path:
    raw = os.environ.get(name, "").strip()
    return Path(raw).expanduser().resolve() if raw else default.resolve()


GATE_ROOT = _path_env("L9_SEAM_GATE_ROOT", _SIBLINGS / "Constellation.Gate" / "constellation-gate")
SEAM_DIR = GATE_ROOT / "tests" / "e2e" / "seam"

#: state -> (the harness configuration it runs under, whether the probe proves it live)
STATES: dict[str, tuple[str, bool]] = {
    "flags-off": ("default", False),
    "unmapped": ("two-writer", False),
    "live": ("two-writer", True),
}

PROBE_DRIVER = r"""
import asyncio, json, os, sys
args = json.loads(os.environ["SEAM_ARGS"])

def out(obj):
    sys.stdout.write(json.dumps(obj, default=str) + "\n")

async def main():
    from app.core.config import get_settings
    from app.engines.packet_router import get_router
    router = get_router(get_settings())
    contract = router.graph_sync_contract(args["tenant"], node_label="Facility")
    if contract is None:
        out({"ok": False, "error": "no_contract"})
        return
    try:
        live = await router.probe_graph_sync_contract(args["tenant"], contract=contract)
    except Exception as exc:
        out({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
        return
    out({"ok": True, "live": live, "contract_live": router.contract_live(args["tenant"])})

asyncio.run(main())
"""


def _load(name: str) -> ModuleType | None:
    path = SEAM_DIR / f"{name}.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"constellation_seam_{name}", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def harness() -> ModuleType:
    module = _load("harness")
    if module is None:
        skip_or_fail_unavailable(
            "L5-GUARD seam tests need a sibling Constellation.Gate checkout with "
            "constellation-gate/tests/e2e/seam/harness.py, or L9_SEAM_GATE_ROOT"
        )
    if not os.environ.get("L9_SEAM_NEO4J_PASSWORD", ""):
        skip_or_fail_unavailable(
            "L5-GUARD seam tests need a disposable Neo4j: set L9_SEAM_NEO4J_URI / "
            "L9_SEAM_NEO4J_PASSWORD"
        )
    return module


@pytest.fixture(scope="module")
def ctx(harness: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> Any:
    os.environ.setdefault("L9_SEAM_BASE_PORT", "19600")
    context = harness.build_context(tmp_path_factory.mktemp("l5-guard-seam"))
    if context is None:
        skip_or_fail_unavailable(
            "L5-GUARD seam tests need sibling Enrichment.Inference.Engine and "
            "Cognitive.Engine.Graphs checkouts, each with a .venv"
        )
    return context


def _wait_registry(ctx: Any, harness: ModuleType, gate_url: str) -> None:
    deadline = time.monotonic() + 60
    snapshot: dict[str, Any] = {}
    while time.monotonic() < deadline:
        snapshot = httpx.get(
            f"{gate_url}/v1/registry", headers={"X-Admin-Token": ctx.admin_token}, timeout=5.0
        ).json()
        healthy = all(
            isinstance(snapshot.get(n), dict) and snapshot[n].get("healthy")
            for n in ("graph", "enrichment-engine")
        )
        if healthy and all(
            p["status"] == 200 for p in harness.probe_registry_health(snapshot).values()
        ):
            return
        time.sleep(1.0)
    pytest.fail(f"Gate at {gate_url} never saw both nodes healthy: {snapshot}")


#: Runs in CEG's own interpreter (it has the neo4j driver; EIE does not). CEG's
#: boot (D8, CEG ``296082d``) runs init_schema for every pack it serves and fails
#: closed when that pack's Neo4j database is missing: Neo4j never creates one
#: implicitly, and domain queries route to a database named after the domain id.
CREATE_DATABASES_DRIVER = r"""
import json, os, sys
from neo4j import GraphDatabase
args = json.loads(os.environ["SEAM_ARGS"])
driver = GraphDatabase.driver(
    os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"])
)
try:
    with driver.session(database="system") as session:
        for name in args["databases"]:
            session.run(f"CREATE DATABASE `{name}` IF NOT EXISTS WAIT").consume()
finally:
    driver.close()
sys.stdout.write(json.dumps({"ok": True, "databases": args["databases"]}) + "\n")
"""


class Stack:
    """Gate, CEG and EIE for this pass, plus (two-writer only) a Gate whose CEG is unmapped."""

    def __init__(self, harness: ModuleType, ctx: Any) -> None:
        self.h, self.ctx = harness, ctx
        self.procs: list[Any] = []
        self.spec = ctx.ceg_spec(ctx.ceg.url, ctx.receipt_dir / "ceg_spec.l5-guard.yaml")
        self.unmapped_gate_url: str | None = None

    def _start(self, label: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> Any:
        proc = self.h.ManagedProcess(
            label=label, cmd=cmd, cwd=cwd, env=env, log_path=self.ctx.receipt_dir / f"{label}.log"
        )
        proc.start()
        self.procs.append(proc)
        return proc

    def _create_ceg_databases(self) -> None:
        """Create a Neo4j database for every pack CEG will boot, before CEG starts.

        The set is read from the pack root the harness actually serves CEG
        (``ctx.ceg_domains_root()``: one ``<tenant>/spec.yaml`` per pack), not
        hardcoded, so a pack the harness adds is covered too. Every CEG of this
        pass reads that root and the same Neo4j, so this covers them all.
        """
        root = self.ctx.ceg_domains_root()
        databases = sorted(p.name for p in root.iterdir() if (p / "spec.yaml").is_file())
        assert databases, f"CEG pack root {root} serves no pack"
        for name in databases:
            assert re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]*", name), f"unsafe database name {name!r}"
        created = self.h.run_in_peer(
            self.ctx.ceg,
            CREATE_DATABASES_DRIVER,
            {**self.ctx.ceg_env(self.spec), "SEAM_ARGS": json.dumps({"databases": databases})},
        )
        assert created["ok"] is True, created
        assert created["databases"] == databases, created

    def start(self) -> None:
        ctx = self.ctx
        ctx.write_registry()
        gate = self._start("gate", ctx.gate_command(ctx.gate_port), ctx.gate_root, ctx.gate_env())
        gate.wait_http(f"{ctx.gate_url}/v1/health")
        self._create_ceg_databases()
        ceg = self._start(
            "ceg", ctx.ceg_command(ctx.ceg.port), ctx.ceg.root, ctx.ceg_env(self.spec)
        )
        ceg.wait_http(f"{ctx.ceg.url}/v1/health", ok=(200, 503))
        schema = ctx.eie_schema_command()
        if schema is not None:
            migrated = subprocess.run(  # noqa: S603 - fixed argv, no shell
                schema, cwd=str(ctx.eie.root), env=ctx.eie_env(), capture_output=True, text=True
            )
            assert migrated.returncode == 0, migrated.stderr[-2000:]
        eie = self._start(
            "eie",
            [
                str(ctx.eie.python),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(ctx.eie.port),
            ],
            ctx.eie.root,
            ctx.eie_env(),
        )
        eie.wait_http(f"{ctx.eie.url}/api/v1/health", ok=(200, 503))
        _wait_registry(ctx, self.h, ctx.gate_url)
        if ctx.configuration == self.h.TWO_WRITER_CONFIGURATION:
            self._start_unmapped()

    def _start_unmapped(self) -> None:
        """A second Gate (+4) whose CEG (+5) maps only the observed writer."""
        ctx = self.ctx
        gate_port, ceg_port = ctx.extra_port(4), ctx.extra_port(5)
        ceg_url = f"http://127.0.0.1:{ceg_port}"
        flags = {
            **self.h.TWO_WRITER_CEG_FLAGS,
            "SYNC_WRITER_NODE_PROVENANCE": json.dumps({self.h.OBSERVED_WRITER: "observed"}),
        }
        spec = ctx.ceg_spec(ceg_url, ctx.receipt_dir / "ceg_spec.l5-guard-unmapped.yaml")
        registry = ctx.write_registry(
            ctx.receipt_dir / "node_registry.l5-guard-unmapped.yaml", ceg_url=ceg_url
        )
        gate_url = f"http://127.0.0.1:{gate_port}"
        gate = self._start(
            "gate-unmapped",
            ctx.gate_command(gate_port),
            ctx.gate_root,
            ctx.gate_env(port=gate_port, registry_path=registry),
        )
        gate.wait_http(f"{gate_url}/v1/health")
        ceg = self._start(
            "ceg-unmapped",
            ctx.ceg_command(ceg_port),
            ctx.ceg.root,
            ctx.ceg_env(spec, sync_flags=flags),
        )
        ceg.wait_http(f"{ceg_url}/v1/health", ok=(200, 503))
        _wait_registry(ctx, self.h, gate_url)
        self.unmapped_gate_url = gate_url

    def stop(self) -> None:
        for proc in reversed(self.procs):
            proc.stop()

    def node_count(self) -> int:
        drivers = _load("drivers")
        assert drivers is not None
        args = {"op": "cypher", "cypher": "MATCH (n) RETURN count(n) AS c"}
        result = self.h.run_in_peer(
            self.ctx.ceg,
            drivers.CEG_DRIVER,
            {**self.ctx.ceg_env(self.spec), "SEAM_ARGS": json.dumps(args)},
        )
        assert result["ok"], result
        return int(result["rows"][0]["c"])

    def probe(self, *, gate_url: str | None = None) -> dict[str, Any]:
        env = self.ctx.eie_env()
        if gate_url is not None:
            env["GATE_URL"] = gate_url
        args = {"tenant": self.h.TENANT_PACK}
        result = self.h.run_in_peer(
            self.ctx.eie, PROBE_DRIVER, {**env, "SEAM_ARGS": json.dumps(args)}
        )
        assert result["ok"], f"the probe raised or found no contract: {result}"
        return result


@pytest.fixture(scope="module")
def stack(harness: ModuleType, ctx: Any) -> Iterator[Stack]:
    running = Stack(harness, ctx)
    try:
        running.start()
        yield running
    finally:
        running.stop()


@pytest.mark.parametrize("state", list(STATES))
def test_the_probe_reads_the_ceg_state_and_writes_nothing(
    harness: ModuleType, ctx: Any, stack: Stack, state: str
) -> None:
    configuration, expected_live = STATES[state]
    if ctx.configuration != configuration:
        pytest.skip(
            f"{state} runs in the {configuration!r} pass "
            f"(L9_SEAM_CONFIGURATION={configuration}); this pass is {ctx.configuration!r}"
        )
    gate_url = stack.unmapped_gate_url if state == "unmapped" else None
    before = stack.node_count()
    result = stack.probe(gate_url=gate_url)
    assert result["live"] is expected_live, f"{state}: the probe answered {result}"
    assert result["contract_live"] is expected_live, f"{state}: router state {result}"
    assert stack.node_count() == before, f"{state}: the probe changed CEG's node count"
