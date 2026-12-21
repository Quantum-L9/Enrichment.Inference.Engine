"""Lane L10-c4 seam tests: the echo guard resyncs ``X_confidence`` against a real CEG.

One test per sequence of the lane spec (M-L10C4-C), in Constellation.Gate's
``two-writer`` seam configuration (``harness.TWO_WRITER_CEG_FLAGS``), against
real Gate, CEG and Neo4j processes:

* (a) run 1 sends ``name = v`` with ``name_confidence = 0.8``; run 2 admits
  ``name = v`` with no score. EIE's guard resends X without a companion and the
  graph's stored ``name_confidence`` is gone (CEG M-XCONF-2).
* (b) run 1 ``v`` / 0.8; run 2 ``w`` with no score (CEG clears the companion);
  run 3 ``w`` / 0.8. EIE resends and the graph holds 0.8 again.
* an equal scored repeat is still suppressed: nothing is sent and the graph
  keeps ``v`` / 0.8.

Each run's field set is built inside EIE's own interpreter by EIE's labeller,
echo guard and companion-state record (``sync_field_set.label`` /
``apply_echo_guard`` / ``record_companion_state``) against the
settled history of the earlier runs (``pg_store.settled_graph_fields`` over the
field sets CEG acknowledged), and sent by EIE's own egress
(``PacketRouter.notify_graph_sync``). The test asserts the stored ``name`` and
``name_confidence`` after each run.

The processes come from Constellation.Gate's seam harness
(``constellation-gate/tests/e2e/seam/harness.py``), imported read-only from the
sibling checkout as ``tests/integration/test_l5_guard_seam.py`` does. These
tests run in the ``two-writer`` pass only (``L9_SEAM_CONFIGURATION``); another
pass skips them with that reason, which is not an availability skip. Without
the sibling layout, a disposable Neo4j (``L9_SEAM_NEO4J_URI`` /
``L9_SEAM_NEO4J_PASSWORD``) or EIE's database the module skips, and fails under
``EIE_REQUIRE_INTEGRATION=1``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-c4 (M-L10C4-C condition 5)
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
import uuid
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
V, W = "L10-c4 Austin", "L10-c4 Dallas"

#: One guarded run inside EIE: label, guard against the acknowledged history, send.
RUN_DRIVER = r"""
import asyncio, json, os, sys
args = json.loads(os.environ["SEAM_ARGS"])

def out(obj):
    sys.stdout.write(json.dumps(obj, default=str) + "\n")

async def main():
    from app.core.config import get_settings
    from app.engines import sync_field_set
    from app.engines.packet_router import get_router, graph_sync_acknowledged
    from app.services import pg_store

    router = get_router(get_settings())
    contract = router.graph_sync_contract(args["tenant"], node_label="Facility")
    if contract is None:
        out({"ok": False, "error": "no_contract"})
        return
    provenance = {"name": sync_field_set.ENRICHED}
    score = args["score"]
    fields = sync_field_set.label(
        {"name": args["value"]},
        provenance,
        contract.row_schema,
        None if score is None else {"name": score},
    )
    history = [(pg_store.GRAPH_INTENT_ACKNOWLEDGED, 1, f) for f in args["history"]]
    fields = sync_field_set.apply_echo_guard(
        fields, provenance, pg_store.settled_graph_fields(history)
    )
    fields = sync_field_set.record_companion_state(fields, provenance)
    if "name" not in fields:
        out({"ok": True, "sent": False, "fields": fields})
        return
    try:
        ack = await router.notify_graph_sync(
            args["tenant"],
            args["entity_id"],
            dict(fields),
            domain=args["tenant"],
            node_label="Facility",
            sync_version=args["version"],
        )
    except Exception as exc:
        out({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
        return
    out({"ok": True, "sent": True, "fields": fields, "acknowledged": graph_sync_acknowledged(ack), "ack": ack})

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
            "L10-c4 seam tests need a sibling Constellation.Gate checkout with "
            "constellation-gate/tests/e2e/seam/harness.py, or L9_SEAM_GATE_ROOT"
        )
    if not os.environ.get("L9_SEAM_NEO4J_PASSWORD", ""):
        skip_or_fail_unavailable(
            "L10-c4 seam tests need a disposable Neo4j: set L9_SEAM_NEO4J_URI / "
            "L9_SEAM_NEO4J_PASSWORD"
        )
    return module


@pytest.fixture(scope="module")
def ctx(harness: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> Any:
    os.environ.setdefault("L9_SEAM_BASE_PORT", "19700")
    context = harness.build_context(tmp_path_factory.mktemp("l10-c4-seam"))
    if context is None:
        skip_or_fail_unavailable(
            "L10-c4 seam tests need sibling Enrichment.Inference.Engine and "
            "Cognitive.Engine.Graphs checkouts, each with a .venv"
        )
    if context.configuration != harness.TWO_WRITER_CONFIGURATION:
        pytest.skip(
            "L10-c4 seam tests run in the 'two-writer' pass "
            f"(L9_SEAM_CONFIGURATION=two-writer); this pass is {context.configuration!r}"
        )
    return context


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
    """Gate, CEG (two-writer flags) and EIE for this pass."""

    def __init__(self, harness: ModuleType, ctx: Any) -> None:
        self.h, self.ctx = harness, ctx
        self.procs: list[Any] = []
        self.spec = ctx.ceg_spec(ctx.ceg.url, ctx.receipt_dir / "ceg_spec.l10-c4.yaml")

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
        import subprocess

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
        eie_cmd = [str(ctx.eie.python), "-m", "uvicorn", "app.main:app"]
        eie_cmd += ["--host", "127.0.0.1", "--port", str(ctx.eie.port)]
        eie = self._start("eie", eie_cmd, ctx.eie.root, ctx.eie_env())
        eie.wait_http(f"{ctx.eie.url}/api/v1/health", ok=(200, 503))
        self._wait_registry()

    def _wait_registry(self) -> None:
        deadline = time.monotonic() + 60
        snapshot: dict[str, Any] = {}
        while time.monotonic() < deadline:
            snapshot = httpx.get(
                f"{self.ctx.gate_url}/v1/registry",
                headers={"X-Admin-Token": self.ctx.admin_token},
                timeout=5.0,
            ).json()
            nodes = ("graph", "enrichment-engine")
            if all(isinstance(snapshot.get(n), dict) and snapshot[n].get("healthy") for n in nodes):
                return
            time.sleep(1.0)
        pytest.fail(f"Gate never saw both nodes healthy: {snapshot}")

    def stop(self) -> None:
        for proc in reversed(self.procs):
            proc.stop()

    def run(
        self, entity_id: str, value: str, score: float | None, history: list[Any], version: int
    ) -> dict[str, Any]:
        args = {
            "tenant": self.h.TENANT_PACK,
            "entity_id": entity_id,
            "value": value,
            "score": score,
            "history": history,
            "version": version,
        }
        result = self.h.run_in_peer(
            self.ctx.eie, RUN_DRIVER, {**self.ctx.eie_env(), "SEAM_ARGS": json.dumps(args)}
        )
        assert result["ok"], f"the guarded run failed: {result}"
        if result["sent"]:
            assert result["acknowledged"], f"CEG did not acknowledge the run: {result}"
            history.append(result["fields"])
        return result

    def stored(self, entity_id: str) -> dict[str, Any]:
        drivers = _load("drivers")
        assert drivers is not None
        args = {
            "op": "cypher",
            "cypher": "MATCH (f:Facility {facility_id: $id}) "
            "RETURN f.name AS name, f.name_confidence AS confidence",
            "parameters": {"id": entity_id},
        }
        result = self.h.run_in_peer(
            self.ctx.ceg,
            drivers.CEG_DRIVER,
            {**self.ctx.ceg_env(self.spec), "SEAM_ARGS": json.dumps(args)},
        )
        assert result["ok"], result
        (row,) = result["rows"]
        return row


@pytest.fixture(scope="module")
def stack(harness: ModuleType, ctx: Any) -> Iterator[Stack]:
    running = Stack(harness, ctx)
    try:
        running.start()
        yield running
    finally:
        running.stop()


def _facility() -> str:
    # CEG's PlasticOS pack 1.7.0 refuses a Facility id outside its refnamespace.
    return f"res.partner:L10C4-{uuid.uuid4().hex[:8]}"


def test_sequence_a_an_unscored_repeat_clears_the_stored_companion(stack: Stack) -> None:
    fid, history = _facility(), []
    stack.run(fid, V, 0.8, history, 1)
    assert stack.stored(fid) == {"name": V, "confidence": 0.8}
    second = stack.run(fid, V, None, history, 2)
    assert second["sent"], "the unscored repeat must be resent (M-XCONF-2 cleanup)"
    assert stack.stored(fid) == {"name": V, "confidence": None}


def test_sequence_b_a_restored_score_reaches_the_graph(stack: Stack) -> None:
    fid, history = _facility(), []
    stack.run(fid, V, 0.8, history, 1)
    stack.run(fid, W, None, history, 2)
    assert stack.stored(fid) == {"name": W, "confidence": None}
    third = stack.run(fid, W, 0.8, history, 3)
    assert third["sent"], "the restored score must be resent"
    assert stack.stored(fid) == {"name": W, "confidence": 0.8}


def test_an_equal_scored_repeat_is_still_suppressed(stack: Stack) -> None:
    fid, history = _facility(), []
    stack.run(fid, V, 0.8, history, 1)
    repeat = stack.run(fid, V, 0.8, history, 2)
    assert not repeat["sent"], f"an equal scored repeat was resent: {repeat}"
    assert stack.stored(fid) == {"name": V, "confidence": 0.8}
