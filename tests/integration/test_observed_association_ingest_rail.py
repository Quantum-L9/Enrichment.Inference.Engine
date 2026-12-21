"""W5-S rail proof: an Odoo-signed ``observed-association-ingest`` reaches CEG's graph.

Campaign eie-capability-realization-iii-iv, lane W5-S (ACCEPTANCE RL-01, RL-02,
RL-03, RL-09 and the disabled-flag refusal). Real processes and real sockets;
nothing is mocked between the caller and the graph:

    test consumer signed as node ``odoo`` (Gate SDK GateClient)
      -> Gate (verifies the caller key, attests original_source_node=odoo)
      -> EIE ``observed-association-ingest`` handler
      -> PacketRouter.notify_relationship_sync -> Gate ``sync``
      -> CEG relationship sync -> Neo4j

Acceptance is a Cypher read of CEG's Neo4j, never an HTTP status.

What is synthetic, and labelled so: the tenant spec and the caller identities.
The spec is built at test time, exactly as CEG's own W4-S proof builds it
(Cognitive.Engine.Graphs ``tests/unit/test_observed_association_odoo_shape.py``):
CEG's neutral ``tests/fixtures/domains/cheese-aging`` plus a ``Facility`` node
with ``refnamespace: res.partner`` and one DIRECTED, sync-managed
Facility->Facility edge with the neutral name ``TEST_OBSERVED_LINK``, whose
endpoint declares the golden fixture's Odoo key. It is written to a temporary
pack root CEG serves (``DOMAINS_ROOT``) and copied as EIE's mirror
(``DOMAINS_DIR``). No CEG pack or spec file is read for writing, and this is
not the plasticos mapping (UP-9 is not admitted).

Signing: the Constellation.Gate seam harness fixes hmac-sha256 for every node
and caller. This rail is therefore an hmac-sha256 proof, not ed25519.

Configuration that exists only in this test's process environments: Gate's
caller policy (``L9_KEY_ALLOWED_ACTIONS_JSON``) and required idempotency, and
EIE's ``L9_OBSERVED_ASSOCIATION_INGEST_ENABLED``,
``L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON={"odoo": ["odoo"]}`` and
``OBSERVED_ASSOCIATION_SEND_ENABLED``. Every one of them ships off or empty.

The processes come from Constellation.Gate's seam harness
(``constellation-gate/tests/e2e/seam/harness.py``), imported read-only as
``test_l5_guard_seam.py`` does. Gate runs the checkout at ``L9_SEAM_GATE_ROOT``
(its ``src`` is put first on Gate's ``PYTHONPATH``, so a virtualenv's editable
install of another checkout is not what runs). The module skips without that
layout, a CEG ``.venv``, a disposable Neo4j Enterprise (``L9_SEAM_NEO4J_URI`` /
``L9_SEAM_NEO4J_PASSWORD``) or EIE's database (``L9_SEAM_EIE_DATABASE_URL``),
and fails instead under ``EIE_REQUIRE_INTEGRATION=1``. The fixtures run
``DETACH DELETE`` on the tenant database they create; point them only at a
disposable instance.

L9_META:
  tier: 2
  domain: observed-association-ingest
  authority: eie-capability-realization-iii-iv lane W5-S (G2-EIE)
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
import yaml

from tests.conftest import skip_or_fail_unavailable

pytestmark = pytest.mark.integration

EIE_ROOT = Path(__file__).resolve().parents[2]
_SIBLINGS = EIE_ROOT.parent


def _path_env(name: str, default: Path) -> Path:
    raw = os.environ.get(name, "").strip()
    return Path(raw).expanduser().resolve() if raw else default.resolve()


GATE_ROOT = _path_env("L9_SEAM_GATE_ROOT", _SIBLINGS / "Constellation.Gate" / "constellation-gate")
CEG_ROOT = _path_env("L9_SEAM_CEG_ROOT", _SIBLINGS / "Cognitive.Engine.Graphs")
SEAM_DIR = GATE_ROOT / "tests" / "e2e" / "seam"
FIXTURES = EIE_ROOT / "tests" / "fixtures" / "observed_association_ingest"
GOLDEN_REQUEST = FIXTURES / "observed-association-ingest.v1.request.example.json"

ACTION = "observed-association-ingest"
TENANT = "it-odoo-assoc"
EDGE = "TEST_OBSERVED_LINK"
NAMESPACE = "res.partner"
FROM_REF = f"{NAMESPACE}:101"
TO_REF = f"{NAMESPACE}:202"
SOURCE_REF = "odoo:plasticos.load/42#pickup_partner_id->delivery_partner_id"
# The golden fixture's association key (proposed values, UP-9; synthetic here).
ODOO_KEY: dict[str, Any] = {
    "provider": "odoo",
    "fromobjecttype": "res_partner",
    "toobjecttype": "res_partner",
    "associationcategory": "PLASTICOS_LOAD",
    "associationtypeid": 1,
}

# Test callers: node -> signing key id. None is a constellation node; Gate
# verifies each by its per-run key and attests it through its caller policy.
ODOO = "odoo"  # the Odoo consumer identity the EIE allow-list binds to provider odoo
OTHER_CONSUMER = "seam-other-consumer"  # admitted for the action, not bound to odoo
ODOO_SYNC = "odoo-plasticos-sync"  # the Odoo sync identity: `sync` only
CALLERS = {ODOO: "odoo-e2e", OTHER_CONSUMER: "other-consumer-e2e", ODOO_SYNC: "odoo-sync-e2e"}

#: Runs in Gate's interpreter (it has the Gate SDK): one signed execute, as a caller.
CALLER_DRIVER = r"""
import asyncio, json, os
args = json.loads(os.environ["SEAM_ARGS"])

def out(obj):
    print(json.dumps(obj, default=str))

async def main():
    from constellation_node_sdk import GateClientError
    from constellation_node_sdk.gate import GateClient, get_gate_client_config_from_env
    client = GateClient(get_gate_client_config_from_env())
    try:
        resp = await client.execute(action=args["action"], payload=args["payload"], tenant=args["tenant"], idempotency_key=args.get("idempotency_key"))
    except GateClientError as exc:
        out({"ok": False, "error": type(exc).__name__, "detail": str(exc), "status_code": getattr(exc, "status_code", None)})
        return
    packet = resp.model_dump_json_dict()
    out({"ok": resp.header.packet_type != "failure", "packet_type": resp.header.packet_type, "result": packet.get("payload"), "source_node": resp.address.source_node})

asyncio.run(main())
"""

#: Runs in CEG's interpreter (it has the neo4j driver; EIE does not).
CEG_DRIVER = r"""
import asyncio, json, os
args = json.loads(os.environ["SEAM_ARGS"])

async def main():
    from engine.graph.driver import GraphDriver
    driver = GraphDriver(os.environ["NEO4J_URI"], os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"])
    await driver.connect()
    try:
        rows = await driver.execute_query(args["cypher"], args.get("parameters", {}), database=args["database"])
        print(json.dumps({"ok": True, "rows": rows}, default=str))
    finally:
        await driver.close()

asyncio.run(main())
"""


def synthetic_tenant_spec() -> dict[str, Any]:
    """CEG's neutral cheese-aging spec plus the W4-S Facility and observed edge (CEG #662)."""
    raw: dict[str, Any] = yaml.safe_load(
        (CEG_ROOT / "tests" / "fixtures" / "domains" / "cheese-aging" / "spec.yaml").read_text(
            encoding="utf-8"
        )
    )
    raw["domain"].update({"id": TENANT, "version": "1.1.0-reviewed"})
    raw["ontology"]["nodes"].append(
        {
            "label": "Facility",
            "managedby": "sync",
            "properties": [
                {"name": "facility_id", "type": "string", "required": True},
                # One declared value per seeded node: graph sync refuses a row
                # of the identity alone.
                {"name": "display_name", "type": "string"},
            ],
        }
    )
    raw["ontology"]["edges"].append(
        {
            "type": EDGE,
            "from": "Facility",
            "to": "Facility",
            "direction": "DIRECTED",
            "category": "context",
            "managedby": "sync",
        }
    )
    raw["sync"]["endpoints"] += [
        {
            "path": "/v1/sync/facilities",
            "method": "POST",
            "targetnode": "Facility",
            "idproperty": "facility_id",
            "batchstrategy": "UNWINDMERGE",
            "refnamespace": NAMESPACE,
        },
        {
            "path": "/v1/sync/test-observed-link",
            "method": "POST",
            "targetedge": EDGE,
            "fromnode": "Facility",
            "tonode": "Facility",
            "batchstrategy": "UNWINDMERGE",
            "observedfrom": [dict(ODOO_KEY)],
        },
    ]
    return raw


def golden_request() -> dict[str, Any]:
    """The golden request, unchanged (byte-identical to the campaign pack's)."""
    loaded: dict[str, Any] = json.loads(GOLDEN_REQUEST.read_text(encoding="utf-8"))
    return loaded


def idempotency_key(request: dict[str, Any]) -> str:
    """The publisher's key: derived from the association, reused on every re-send."""
    a = request["association"]
    return (
        f"odoo:{a['source_model']}/{a['source_record_id']}:"
        f"{a['from']['record_id']}->{a['to']['record_id']}"
    )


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


def _gate_python() -> Path | None:
    raw = os.environ.get("L9_SEAM_GATE_PYTHON", "").strip()
    candidates = [Path(raw)] if raw else []
    candidates += [
        GATE_ROOT / ".venv" / "bin" / "python",
        GATE_ROOT.parent / ".venv" / "bin" / "python",
    ]
    return next((c for c in candidates if c.exists()), None)


@pytest.fixture(scope="module")
def harness() -> ModuleType:
    module = _load("harness")
    if (
        module is None
        or _gate_python() is None
        or not (CEG_ROOT / ".venv" / "bin" / "python").exists()
    ):
        skip_or_fail_unavailable(
            "observed-association-ingest rail needs Constellation.Gate (seam harness + .venv) and "
            "Cognitive.Engine.Graphs (.venv) checkouts, or L9_SEAM_GATE_ROOT / L9_SEAM_CEG_ROOT"
        )
    if not os.environ.get("L9_SEAM_NEO4J_PASSWORD", ""):
        skip_or_fail_unavailable(
            "observed-association-ingest rail needs a disposable Neo4j Enterprise: set "
            "L9_SEAM_NEO4J_URI / L9_SEAM_NEO4J_PASSWORD"
        )
    if not os.environ.get("L9_SEAM_EIE_DATABASE_URL", "").strip():
        skip_or_fail_unavailable(
            "observed-association-ingest rail needs EIE's database: set L9_SEAM_EIE_DATABASE_URL"
        )
    assert module is not None
    return module


class Rail:
    """Gate, CEG and EIE over one synthetic tenant, plus the test callers."""

    def __init__(self, harness: ModuleType, receipt_dir: Path) -> None:
        os.environ.setdefault("L9_SEAM_BASE_PORT", "19800")
        ctx = harness.build_context(receipt_dir)
        if ctx is None:
            skip_or_fail_unavailable("seam harness could not resolve the EIE/CEG peers")
        gate_python = _gate_python()
        assert gate_python is not None
        ctx.gate_python = gate_python
        ctx.eie = harness.Peer("eie", EIE_ROOT, EIE_ROOT / ".venv" / "bin" / "python", ctx.eie.port)
        ctx.ceg = harness.Peer("ceg", CEG_ROOT, CEG_ROOT / ".venv" / "bin" / "python", ctx.ceg.port)
        self.h, self.ctx = harness, ctx
        self.caller_keys = {key_id: secrets.token_hex(32) for key_id in CALLERS.values()}
        # Not ``ceg_domains``: the harness's own (plasticos) pack root lives there.
        self.domains_root = receipt_dir / "oai_ceg_domains"
        self.eie_domains_root = receipt_dir / "oai_eie_domains"
        (self.domains_root / TENANT).mkdir(parents=True)
        (self.domains_root / TENANT / "spec.yaml").write_text(
            yaml.safe_dump(synthetic_tenant_spec(), sort_keys=False), encoding="utf-8"
        )
        # EIE's lockstep mirror: a copy of the same bytes, not the same file.
        shutil.copytree(self.domains_root, self.eie_domains_root)
        self.spec = ctx.ceg_spec(ctx.ceg.url, receipt_dir / "ceg_spec.oai-rail.yaml")
        self.procs: dict[str, Any] = {}

    # ── environments (test only; every flag below ships off or empty) ──

    def caller_policy(self) -> dict[str, dict[str, Any]]:
        def record(node: str, kind: str, actions: list[str]) -> dict[str, Any]:
            return {"node": node, "kind": kind, "tenants": [TENANT], "actions": actions}

        return {
            self.ctx.key_ids["eie"]: record("enrichment-engine", "worker", ["sync"]),
            self.ctx.key_ids["ceg"]: record("graph", "worker", ["graph-inference-result"]),
            CALLERS[ODOO]: record(ODOO, "consumer", [ACTION]),
            CALLERS[OTHER_CONSUMER]: record(OTHER_CONSUMER, "consumer", [ACTION]),
            CALLERS[ODOO_SYNC]: record(ODOO_SYNC, "consumer", ["sync"]),
        }

    def gate_env(self) -> dict[str, str]:
        env: dict[str, str] = self.ctx.gate_env()
        env["L9_VERIFYING_KEYS_JSON"] = json.dumps(
            {**json.loads(env["L9_VERIFYING_KEYS_JSON"]), **self.caller_keys}
        )
        env["L9_KEY_ALLOWED_ACTIONS_JSON"] = json.dumps(self.caller_policy())
        env["L9_REQUIRE_IDEMPOTENCY_FOR_ACTIONS"] = ACTION
        # Run the Gate checkout under test, whatever a virtualenv's editable install names.
        env["PYTHONPATH"] = str(GATE_ROOT / "src")
        return env

    def ceg_env(self) -> dict[str, str]:
        env: dict[str, str] = self.ctx.ceg_env(self.spec)
        env["DOMAINS_ROOT"] = str(self.domains_root)
        env["RELATIONSHIP_SYNC_ENABLED"] = "true"
        return env

    def eie_env(self, *, ingest_enabled: bool = True) -> dict[str, str]:
        env = {**self.ctx.eie_env(), "DOMAINS_DIR": str(self.eie_domains_root)}
        env.update(
            {
                "L9_OBSERVED_ASSOCIATION_INGEST_ENABLED": "true" if ingest_enabled else "false",
                "L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON": json.dumps({"odoo": [ODOO]}),
                "OBSERVED_ASSOCIATION_SEND_ENABLED": "true",
                "L9_ENRICHMENT_PROVIDER": "deterministic",
                "L9_ENVIRONMENT": "local",
            }
        )
        return env

    def caller_env(self, node: str) -> dict[str, str]:
        key_id = CALLERS[node]
        return {
            **self.ctx._base_env(),
            "GATE_URL": self.ctx.gate_url,
            "L9_NODE_NAME": node,
            "L9_REQUIRE_SIGNATURE": "true",
            "L9_SIGNING_ALGORITHM": "hmac-sha256",
            "L9_SIGNING_KEY": self.caller_keys[key_id],
            "L9_SIGNING_KEY_ID": key_id,
            "L9_VERIFYING_KEYS_JSON": json.dumps({self.ctx.key_ids["gate"]: self.ctx.signing_key}),
        }

    # ── lifecycle ──

    def _start(self, label: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> Any:
        proc = self.h.ManagedProcess(
            label=label, cmd=cmd, cwd=cwd, env=env, log_path=self.ctx.receipt_dir / f"{label}.log"
        )
        proc.start()
        self.procs[label] = proc
        return proc

    def start(self) -> None:
        ctx = self.ctx
        ctx.write_registry()
        self._start(
            "gate", ctx.gate_command(ctx.gate_port), ctx.gate_root, self.gate_env()
        ).wait_http(f"{ctx.gate_url}/v1/health")
        self._start("ceg", ctx.ceg_command(ctx.ceg.port), ctx.ceg.root, self.ceg_env()).wait_http(
            f"{ctx.ceg.url}/v1/health", ok=(200, 503)
        )
        schema = ctx.eie_schema_command()
        if schema is not None:
            migrated = subprocess.run(  # noqa: S603 - fixed argv, no shell
                schema,
                cwd=str(ctx.eie.root),
                env=self.eie_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            assert migrated.returncode == 0, migrated.stderr[-2000:]
        self.start_eie(ingest_enabled=True)

    def start_eie(self, *, ingest_enabled: bool) -> None:
        ctx = self.ctx
        cmd = [
            str(ctx.eie.python),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(ctx.eie.port),
        ]
        label = "eie" if ingest_enabled else "eie-ingest-off"
        self._start(
            label, cmd, ctx.eie.root, self.eie_env(ingest_enabled=ingest_enabled)
        ).wait_http(f"{ctx.eie.url}/api/v1/health", ok=(200, 503))
        self._wait_registry()

    def stop_eie(self) -> None:
        for label in ("eie", "eie-ingest-off"):
            if label in self.procs:
                self.procs.pop(label).stop()

    def restart_gate(self) -> None:
        """A fresh Gate process: its process-local routing cache starts empty."""
        self.procs.pop("gate").stop()
        self._start(
            "gate", self.ctx.gate_command(self.ctx.gate_port), self.ctx.gate_root, self.gate_env()
        ).wait_http(f"{self.ctx.gate_url}/v1/health")
        self._wait_registry()

    def ensure_ingest_enabled(self) -> None:
        """EIE serving with ingest on (a case after FLAG-OFF finds it off)."""
        if "eie" not in self.procs:
            self.stop_eie()
            self.start_eie(ingest_enabled=True)

    def serve_ceg_spec(self, spec: dict[str, Any]) -> None:
        """Restart CEG serving ``spec`` for the tenant; EIE's mirror is left as it is."""
        (self.domains_root / TENANT / "spec.yaml").write_text(
            yaml.safe_dump(spec, sort_keys=False), encoding="utf-8"
        )
        self.procs.pop("ceg").stop()
        self._start(
            "ceg", self.ctx.ceg_command(self.ctx.ceg.port), self.ctx.ceg.root, self.ceg_env()
        ).wait_http(f"{self.ctx.ceg.url}/v1/health", ok=(200, 503))
        self._wait_registry()

    def log(self, label: str) -> str:
        """A node's log so far (the file is appended across restarts of that label)."""
        path = self.ctx.receipt_dir / f"{label}.log"
        return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""

    def eie_log(self) -> str:
        return self.log("eie") + self.log("eie-ingest-off")

    def _wait_registry(self) -> None:
        deadline = time.monotonic() + 60
        snapshot: dict[str, Any] = {}
        while time.monotonic() < deadline:
            snapshot = httpx.get(
                f"{self.ctx.gate_url}/v1/registry",
                headers={"X-Admin-Token": self.ctx.admin_token},
                timeout=5.0,
            ).json()
            healthy = all(
                isinstance(snapshot.get(n), dict) and snapshot[n].get("healthy")
                for n in ("graph", "enrichment-engine")
            )
            if healthy and all(
                p["status"] == 200 for p in self.h.probe_registry_health(snapshot).values()
            ):
                return
            time.sleep(1.0)
        pytest.fail(f"Gate at {self.ctx.gate_url} never saw both nodes healthy: {snapshot}")

    def stop(self) -> None:
        for proc in reversed(list(self.procs.values())):
            proc.stop()
        self.procs.clear()

    # ── calls ──

    def call(
        self,
        node: str,
        action: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        tenant: str = TENANT,
    ) -> dict[str, Any]:
        caller = self.h.Peer("caller", self.ctx.gate_root, self.ctx.gate_python, self.ctx.gate_port)
        args = {
            "action": action,
            "tenant": tenant,
            "payload": payload,
            "idempotency_key": idempotency_key,
        }
        result: dict[str, Any] = self.h.run_in_peer(
            caller, CALLER_DRIVER, {**self.caller_env(node), "SEAM_ARGS": json.dumps(args)}
        )
        return result

    def ingest(self, node: str, request: dict[str, Any]) -> dict[str, Any]:
        """One ingest through Gate; returns EIE's result contract (the packet payload)."""
        result = self.call(node, ACTION, request, idempotency_key=idempotency_key(request))
        answer = result.get("result")
        assert result["ok"] and isinstance(answer, dict), (
            f"{node} ingest got no EIE answer: {result}"
        )
        assert answer.get("contract") == "l9.observed_association_ingest.result/v1", answer
        return answer

    def cypher(self, cypher: str, **parameters: Any) -> list[dict[str, Any]]:
        args = {"cypher": cypher, "parameters": parameters, "database": TENANT}
        result = self.h.run_in_peer(
            self.ctx.ceg, CEG_DRIVER, {**self.ceg_env(), "SEAM_ARGS": json.dumps(args)}
        )
        assert result["ok"], result
        rows: list[dict[str, Any]] = result["rows"]
        return rows

    def system(self, cypher: str) -> None:
        args = {"cypher": cypher, "parameters": {}, "database": "system"}
        result = self.h.run_in_peer(
            self.ctx.ceg, CEG_DRIVER, {**self.ceg_env(), "SEAM_ARGS": json.dumps(args)}
        )
        assert result["ok"], result

    def edges(self) -> list[dict[str, Any]]:
        """Every TEST_OBSERVED_LINK edge in the tenant database, with its endpoints' ids."""
        return self.cypher(
            f"MATCH (a:Facility)-[r:{EDGE}]->(b:Facility) "
            "RETURN a.facility_id AS from_id, b.facility_id AS to_id, properties(r) AS props "
            "ORDER BY props.evidence_ref"
        )

    def relationship_count(self) -> int:
        return int(self.cypher("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"])

    def gate_events(self, action: str, event: str) -> int:
        """Gate's structured log events for ``action`` (the log is appended across restarts)."""
        return sum(
            1
            for line in self.procs["gate"].log_text().splitlines()
            if f'"action": "{action}"' in line and f'"event": "{event}"' in line
        )

    def ceg_sync_executes(self) -> int:
        """``sync`` packets Gate admitted: every graph write reaches CEG only this way."""
        return self.gate_events("sync", "gate.ingress")


def _admin_url(database_url: str) -> Any:
    from sqlalchemy.engine import make_url

    return make_url(database_url)


def _quote_database_identifier(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", name):
        raise ValueError(f"invalid database identifier: {name!r}")
    return '"' + name.replace('"', '""') + '"'


async def _create_database(base_url: str, name: str) -> None:
    import asyncpg

    admin = _admin_url(base_url).set(drivername="postgresql").render_as_string(hide_password=False)
    conn = await asyncpg.connect(admin)
    try:
        await conn.execute("CREATE DATABASE " + _quote_database_identifier(name))
    finally:
        await conn.close()


async def _drop_database(base_url: str, name: str) -> None:
    import asyncpg

    admin = _admin_url(base_url).set(drivername="postgresql").render_as_string(hide_password=False)
    conn = await asyncpg.connect(admin)
    try:
        await conn.execute(
            "DROP DATABASE IF EXISTS "
            + _quote_database_identifier(name)
            + " WITH (FORCE)"
        )
    finally:
        await conn.close()


@pytest.fixture(scope="module")
def eie_database(harness: ModuleType) -> Iterator[str]:
    """A fresh, empty EIE database for this rail, created from ``L9_SEAM_EIE_DATABASE_URL``.

    The seam passes in CI each point the harness at their own new database for the same
    reason: the shared integration database can already hold EIE's tables without an
    Alembic stamp (left by earlier modules), and ``alembic upgrade head`` then fails at
    its first ``create_table``. The rail creates its own database on the same server,
    points the harness's variable at it for this module only, and drops it afterwards.
    """
    import asyncio

    del harness  # ordering only: skip before touching any database
    variable = "L9_SEAM_EIE_DATABASE_URL"
    base = os.environ[variable].strip()
    name = f"eie_oai_rail_{secrets.token_hex(4)}"
    asyncio.run(_create_database(base, name))
    fresh = _admin_url(base).set(database=name).render_as_string(hide_password=False)
    os.environ[variable] = fresh
    try:
        yield name
    finally:
        os.environ[variable] = base
        asyncio.run(_drop_database(base, name))


@pytest.fixture(scope="module")
def evidence(harness: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> Any:
    record = harness.Evidence(tmp_path_factory.mktemp("oai-rail-evidence") / "evidence.json")
    yield record
    record.flush()


@pytest.fixture(scope="module")
def rail(
    harness: ModuleType,
    tmp_path_factory: pytest.TempPathFactory,
    evidence: Any,
    eie_database: str,
) -> Iterator[Rail]:
    live = Rail(harness, tmp_path_factory.mktemp("oai-rail"))
    assert re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]*", TENANT)
    # CEG's boot runs init_schema for every pack it serves; Neo4j creates no database implicitly.
    live.system(f"CREATE DATABASE `{TENANT}` IF NOT EXISTS WAIT")
    live.cypher("MATCH (n) DETACH DELETE n")
    evidence.meta.update(
        {
            "signing": "hmac-sha256 (seam harness, fixed)",
            "gate_root": str(GATE_ROOT),
            "ceg_root": str(CEG_ROOT),
            "eie_root": str(EIE_ROOT),
            "tenant": TENANT,
            "edge": EDGE,
            "eie_database": eie_database,
        }
    )
    try:
        live.start()
        # OD-9: both endpoint nodes exist first, written by the existing `sync` action
        # from the Odoo sync identity with Odoo-shaped (res.partner) ids.
        seeded = live.call(
            ODOO_SYNC,
            "sync",
            {
                "entity_type": "facilities",
                "batch": [
                    {"facility_id": FROM_REF, "display_name": "SYNTHETIC partner 101"},
                    {"facility_id": TO_REF, "display_name": "SYNTHETIC partner 202"},
                ],
            },
        )
        assert seeded["ok"], f"endpoint seed through Gate sync failed: {seeded}"
        nodes = live.cypher("MATCH (f:Facility) RETURN f.facility_id AS id ORDER BY id")
        assert nodes == [{"id": FROM_REF}, {"id": TO_REF}], nodes
        evidence.record("SETUP", direction=f"{ODOO_SYNC}->Gate->CEG", status="PASS", nodes=nodes)
        yield live
    finally:
        live.stop()
        live.cypher("MATCH (n) DETACH DELETE n")


# ── Cases (ordered: each builds on the graph the previous one left) ────────────


def test_rl01_odoo_ingest_writes_exactly_one_verified_edge(rail: Rail, evidence: Any) -> None:
    assert rail.edges() == []
    syncs_before = rail.ceg_sync_executes()
    answer = rail.ingest(ODOO, golden_request())
    assert rail.ceg_sync_executes() == syncs_before + 1, "EIE's sync leg did not pass Gate"
    assert answer["outcome"] == "synced", answer
    assert answer["status"] == "SYNCED", answer
    assert answer["mapping_verification"] == "MAPPING_VERIFIED_BY_CEG", answer
    assert (answer["created"], answer["replayed"]) == (True, False), answer
    assert answer["source_ref"] == SOURCE_REF, answer

    [edge] = rail.edges()
    assert (edge["from_id"], edge["to_id"]) == (FROM_REF, TO_REF)
    props = edge["props"]
    assert props["evidence_ref"] == answer["evidence_ref"]
    assert props["source_ref"] == SOURCE_REF
    assert (props["assertion_status"], props["polarity"]) == ("observed", "positive")
    assert props["_tenant"] == TENANT
    assert rail.relationship_count() == 1
    evidence.record(
        "RL-01", direction="odoo->Gate->EIE->Gate->CEG", status="PASS", answer=answer, edge=edge
    )


def test_rl02_identical_replay_is_replayed_and_still_one_edge(rail: Rail, evidence: Any) -> None:
    [before] = rail.edges()
    syncs_before, cached_before = rail.ceg_sync_executes(), rail.gate_events(ACTION, "gate.cached")
    # Same request, same idempotency header, through a live Gate: Gate answers
    # from its process-local routing cache and nothing reaches CEG.
    again = rail.ingest(ODOO, golden_request())
    assert again["outcome"] == "synced", again
    assert rail.gate_events(ACTION, "gate.cached") == cached_before + 1
    assert rail.ceg_sync_executes() == syncs_before
    assert again["evidence_ref"] == before["props"]["evidence_ref"]
    assert rail.edges() == [before]
    # A fresh Gate has no routing cache, so the re-send reaches CEG, whose
    # per-tenant evidence_ref identity answers it as a replay.
    rail.restart_gate()
    replay = rail.ingest(ODOO, golden_request())
    assert rail.ceg_sync_executes() == syncs_before + 1, "the re-send did not reach CEG"
    assert replay["outcome"] == "synced", replay
    assert replay["status"] == "SYNCED", replay
    assert (replay["created"], replay["replayed"]) == (False, True), replay
    assert replay["evidence_ref"] == before["props"]["evidence_ref"]
    assert rail.edges() == [before]
    assert rail.relationship_count() == 1
    evidence.record(
        "RL-02",
        direction="odoo->Gate->EIE->Gate->CEG",
        status="PASS",
        same_gate=again,
        fresh_gate=replay,
        edges=rail.edges(),
    )


def test_rl03_a_consumer_not_bound_to_odoo_is_refused_before_any_graph_write(
    rail: Rail, evidence: Any
) -> None:
    before, syncs_before = rail.edges(), rail.ceg_sync_executes()
    request = golden_request()
    # A different pair, so a write would be visible as a second edge.
    request["association"]["to"]["record_id"] = 101
    request["association"]["from"]["record_id"] = 202
    answer = rail.ingest(OTHER_CONSUMER, request)
    assert (answer["outcome"], answer["status"]) == ("refused", "PROVIDER_NOT_BOUND"), answer
    assert answer["evidence_ref"] is None, answer
    assert rail.edges() == before
    assert rail.relationship_count() == 1
    assert rail.ceg_sync_executes() == syncs_before, "a refused ingest reached CEG sync"
    evidence.record(
        "RL-03",
        direction=f"{OTHER_CONSUMER}->Gate->EIE",
        status="PASS",
        answer=answer,
        edges=rail.edges(),
    )


def test_rl09_the_odoo_sync_identity_cannot_call_the_action(rail: Rail, evidence: Any) -> None:
    before = rail.edges()
    request = golden_request()
    result = rail.call(ODOO_SYNC, ACTION, request, idempotency_key=idempotency_key(request))
    assert result["ok"] is False, result
    assert result.get("status_code") == 403, result
    assert rail.edges() == before
    evidence.record(
        "RL-09", direction=f"{ODOO_SYNC}->Gate", status="PASS", refusal=result, edges=before
    )


def test_ingest_disabled_answers_disabled_and_writes_nothing(rail: Rail, evidence: Any) -> None:
    rail.cypher(f"MATCH ()-[r:{EDGE}]->() DELETE r")
    assert rail.edges() == []
    rail.stop_eie()
    rail.start_eie(ingest_enabled=False)
    rail.restart_gate()  # no cached answer from the enabled run
    syncs_before = rail.ceg_sync_executes()
    answer = rail.ingest(ODOO, golden_request())
    assert (answer["outcome"], answer["status"]) == ("refused", "DISABLED"), answer
    assert answer["evidence_ref"] is None, answer
    assert rail.edges() == []
    assert rail.relationship_count() == 0
    assert rail.ceg_sync_executes() == syncs_before, "a disabled ingest reached CEG sync"
    evidence.record("FLAG-OFF", direction="odoo->Gate->EIE", status="PASS", answer=answer, edges=[])


# ── RL-04 … RL-08: the rows the auditor's pending test names (ACCEPTANCE.md) ─────────────
#
# Each case sets up what it needs (ingest on; a distinct source record, so Gate's routing
# cache never answers for an earlier case) and is dispatched by the auditor's test below
# under its row id.

OTHER_TENANT = "it-odoo-other"  # in no caller's Gate policy


def _variant(source_record_id: int) -> dict[str, Any]:
    """The golden request for another source record (same partners, a distinct evidence_ref)."""
    request = golden_request()
    request["association"]["source_record_id"] = source_record_id
    return request


def case_rl04(rail: Rail, evidence: Any) -> None:
    """Cross-tenant: the odoo key sending for a tenant outside its policy is refused at Gate;
    EIE and CEG record nothing."""
    rail.ensure_ingest_enabled()
    before, syncs_before = rail.edges(), rail.ceg_sync_executes()
    dispatched_before = rail.gate_events(ACTION, "gate.completed")
    request = _variant(4401)
    result = rail.call(
        ODOO, ACTION, request, idempotency_key=idempotency_key(request), tenant=OTHER_TENANT
    )
    assert result["ok"] is False, result
    assert result.get("status_code") == 403, result
    assert rail.gate_events(ACTION, "gate.completed") == dispatched_before, "Gate dispatched it"
    assert OTHER_TENANT not in rail.eie_log(), "EIE recorded the out-of-policy tenant"
    assert OTHER_TENANT not in rail.log("ceg"), "CEG recorded the out-of-policy tenant"
    assert rail.ceg_sync_executes() == syncs_before
    assert rail.edges() == before
    evidence.record(
        "RL-04", direction=f"{ODOO}->Gate ({OTHER_TENANT})", status="PASS", refusal=result
    )


def case_rl05(rail: Rail, evidence: Any) -> None:
    """Mapping drift: CEG's spec lacks the observedfrom key EIE's mirror declares."""
    rail.ensure_ingest_enabled()
    drifted = synthetic_tenant_spec()
    [endpoint] = [e for e in drifted["sync"]["endpoints"] if e.get("targetedge") == EDGE]
    # CEG now declares a different key; EIE's mirror still declares the golden one.
    endpoint["observedfrom"] = [{**ODOO_KEY, "associationtypeid": 999}]
    rail.serve_ceg_spec(drifted)
    try:
        before, syncs_before = rail.edges(), rail.ceg_sync_executes()
        answer = rail.ingest(ODOO, _variant(4501))
        assert (answer["outcome"], answer["status"]) == ("refused", "MAPPING_REJECTED_BY_CEG"), (
            answer
        )
        assert rail.ceg_sync_executes() == syncs_before + 1, "the refusal was not CEG's"
        assert rail.edges() == before
        assert rail.relationship_count() == len(before)
        evidence.record(
            "RL-05",
            direction="odoo->Gate->EIE->Gate->CEG (drifted spec)",
            status="PASS",
            answer=answer,
            edges=rail.edges(),
        )
    finally:
        rail.serve_ceg_spec(synthetic_tenant_spec())


def case_rl06(rail: Rail, evidence: Any) -> None:
    """Missing endpoint: `to` names a partner with no node; never synced, no edge."""
    rail.ensure_ingest_enabled()
    before = rail.edges()
    request = _variant(4601)
    request["association"]["to"]["record_id"] = 303
    answer = rail.ingest(ODOO, request)
    assert answer["outcome"] != "synced" and answer["status"] != "SYNCED", answer
    assert answer["outcome"] == "refused" or answer["status"] == "NOT_ACKNOWLEDGED", answer
    assert rail.edges() == before
    missing = rail.cypher(
        "MATCH (f:Facility {facility_id: $ref}) RETURN count(f) AS n", ref=f"{NAMESPACE}:303"
    )
    assert missing == [{"n": 0}], f"CEG created the missing endpoint: {missing}"
    evidence.record("RL-06", direction="odoo->Gate->EIE->Gate->CEG", status="PASS", answer=answer)


def case_rl07(rail: Rail, evidence: Any) -> None:
    """Malformed input reaching EIE through Gate: INVALID_INPUT, and CEG receives no sync."""
    rail.ensure_ingest_enabled()
    before, syncs_before = rail.edges(), rail.ceg_sync_executes()
    request = _variant(4701)
    request["association"]["from"]["field"] = "a.b"  # not a field name
    answer = rail.ingest(ODOO, request)
    assert (answer["outcome"], answer["status"]) == ("refused", "INVALID_INPUT"), answer
    assert rail.ceg_sync_executes() == syncs_before, "a malformed ingest reached CEG sync"
    assert rail.edges() == before
    evidence.record("RL-07", direction="odoo->Gate->EIE", status="PASS", answer=answer)


def case_rl08(rail: Rail, evidence: Any) -> None:
    """Unauthorized writeback: the run issued none, and a direct attempt is refused.

    EIE does not advertise ``writeback`` (app/main.py ADVERTISED_ACTIONS), so Gate refuses
    the direct attempt before any node; the handler behind it is disabled, which the rail
    checks in EIE's own interpreter.
    """
    import asyncio

    from app.engines.handlers import handle_writeback

    def writeback_lines() -> list[str]:
        return [ln for ln in rail.log("gate").splitlines() if '"action": "writeback"' in ln]

    def eie_writeback_lines() -> list[str]:
        # A writeback EIE received: a dispatch record naming the action, or the handler's
        # own refusal event. EIE's boot lists `writeback` among its registered handlers;
        # that line is not a request.
        return [
            ln
            for ln in rail.eie_log().splitlines()
            if '"action": "writeback"' in ln or "writeback_refused" in ln
        ]

    assert writeback_lines() == [], "the run issued a writeback action"
    assert eie_writeback_lines() == [], "EIE received a writeback"
    result = rail.call(ODOO, "writeback", {"record_id": FROM_REF, "fields": {"name": "X"}})
    assert result["ok"] is False, result
    assert result.get("status_code") in (403, 404), result
    assert eie_writeback_lines() == [], "the direct writeback reached EIE"
    disabled = asyncio.run(handle_writeback(TENANT, {"record_id": FROM_REF}))
    assert (disabled["success"], disabled["status"]) == (False, "disabled"), disabled
    assert disabled["fields_written"] == [], disabled
    evidence.record(
        "RL-08",
        direction=f"{ODOO}->Gate (writeback)",
        status="PASS",
        refusal=result,
        gate_writeback_lines=writeback_lines(),
        handler=disabled,
    )


ROW_CASES = {
    "RL-04": case_rl04,
    "RL-05": case_rl05,
    "RL-06": case_rl06,
    "RL-07": case_rl07,
    "RL-08": case_rl08,
}


# ── Auditor: rows the W5-S brief requires and this rail does not prove ───────
#
# lanes/W5_RAIL_PROOF.md CASES: "RL-01 … RL-10 from ACCEPTANCE.md, each with a
# Cypher assertion on edge count and properties where the row names one". The
# rows below have no case. Each stays a failing test until a rail case proves
# its row exactly as ACCEPTANCE.md words it; replace the body, keep the id.
# They take no fixture, so they fail whether or not the rail is available.

_REQUIRED_ROWS = {
    "RL-04": (
        "cross-tenant: the `odoo` key sending for a tenant outside its Gate policy is refused "
        "at Gate; EIE and CEG record nothing (Cypher edge count unchanged)"
    ),
    "RL-05": (
        "mapping drift: CEG's spec lacks the observedfrom key EIE's mirror declares; result "
        "refused/MAPPING_REJECTED_BY_CEG and no edge"
    ),
    "RL-06": (
        "missing endpoint: `to` names a partner with no Facility node; result refused or "
        "NOT_ACKNOWLEDGED, never synced, and no edge"
    ),
    "RL-07": (
        "malformed input reaching EIE through Gate gives INVALID_INPUT, and CEG receives no "
        "sync (Gate log or CEG audit)"
    ),
    "RL-08": (
        "unauthorized writeback: the run issues no `writeback` action, and a direct `writeback` "
        "attempt is refused (handler disabled)"
    ),
}


@pytest.mark.parametrize("row", sorted(_REQUIRED_ROWS))
def test_audit_required_rail_row_is_proven(row: str, rail: Rail, evidence: Any) -> None:
    # The rail case that proves the row as ACCEPTANCE.md words it (_REQUIRED_ROWS[row]).
    ROW_CASES[row](rail, evidence)
