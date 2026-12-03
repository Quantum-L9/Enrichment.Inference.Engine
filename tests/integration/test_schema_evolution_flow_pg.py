"""L3 governed schema evolution, replayed end to end on a real PostgreSQL.

discovery -> explicit decision -> materialization -> exact-byte review ->
publication -> reader reload, through the existing surfaces only: the real
``/v1/converge`` proposal and approval routes (EIE-SEC-03 posture ``test``,
unpatched), the real ``schema_proposals`` audit ledger, and the operator CLI
``scripts.domain_spec_operator`` over a disposable publication root.

Needs a PostgreSQL the test may own: ``EIE_TEST_DATABASE_URL``
(``postgresql+asyncpg://...``). Every test drops and recreates the schema.
Without it the module skips -- or fails under ``EIE_REQUIRE_INTEGRATION=1``.
Reviewer names and approval references below are test fixtures, not approvals.

L9_META:
  tier: 2
  authority: eie-capability-realization-l3
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
import yaml
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.v1 import converge
from app.core.auth import verify_api_key
from app.engines.convergence.loop_state import LoopState, LoopStateStore, LoopStatus
from app.engines.domain_yaml_reader import DomainYamlReader
from app.services import domain_spec_workflow as workflow
from app.services import pg_store
from app.services.effective_domain_registry import EffectiveDomainRegistry
from scripts import domain_spec_operator as operator
from tests.conftest import skip_or_fail_unavailable

pytestmark = pytest.mark.integration

REPO = Path(__file__).parents[2]
DB_URL = os.environ.get("EIE_TEST_DATABASE_URL", "")
TENANT = "alpha"
OTHER = "beta"
REVIEWER = "Fixture Reviewer"


@pytest_asyncio.fixture
async def db() -> AsyncIterator[None]:
    if not DB_URL:
        skip_or_fail_unavailable("EIE_TEST_DATABASE_URL not set")
    pg_store.init_engine(DB_URL, pool_size=5, max_overflow=5)
    engine = pg_store._engine
    assert engine is not None
    try:
        try:
            async with engine.begin() as conn:
                await conn.run_sync(pg_store.Base.metadata.drop_all)
                await conn.run_sync(pg_store.Base.metadata.create_all)
        except OSError as exc:
            skip_or_fail_unavailable(f"PostgreSQL unreachable: {exc}")
        yield
    finally:
        await pg_store.close_engine()


class _Runs(LoopStateStore):
    """In-process run store; the PostgreSQL under test is the audit ledger."""

    def __init__(self) -> None:
        self.runs: dict[str, LoopState] = {}

    async def save(self, state: LoopState) -> None:
        self.runs[state.run_id] = state.model_copy(deep=True)

    async def load(self, run_id: str) -> LoopState | None:
        state = self.runs.get(run_id)
        return state.model_copy(deep=True) if state else None

    async def list_active(self, domain: str | None = None) -> list[LoopState]:
        return [s for s in self.runs.values() if domain is None or s.domain == domain]


def _spec(tenant: str, version: str = "1.0.0") -> bytes:
    raw = yaml.safe_load((REPO / "domains/plasticos/spec.yaml").read_bytes())
    raw["name"] = tenant
    raw["version"] = version
    return yaml.safe_dump(raw, sort_keys=False, allow_unicode=True).encode()


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _publish_base(root: Path, tenant: str) -> bytes:
    base = _spec(tenant)
    workflow.publish_effective_spec(
        root,
        tenant,
        base,
        reviewed_input_sha256=_digest(base),
        reviewed_by=REVIEWER,
        approval_ref=f"test-fixture-only/{tenant}-base",
    )
    return base


def _pointer(root: Path, tenant: str = TENANT) -> bytes:
    return (root / tenant / "current.json").read_bytes()


def _tree(root: Path) -> dict[str, bytes | None]:
    """Every entry under ``root``: file bytes, and ``None`` for a directory.

    Directories count, so a refused publication that leaves even an empty
    revision or staging directory behind changes the snapshot.
    """
    return {
        str(path.relative_to(root)): None if path.is_dir() else path.read_bytes()
        for path in sorted(root.rglob("*"))
    }


def _held_run(run_id: str, *, digest: str, node_label: str = "Facility", domain: str = TENANT):
    return LoopState(
        run_id=run_id,
        entity_id=f"entity-{run_id}",
        domain=domain,
        node_label=node_label,
        discovery_spec_sha256=digest,
        ownership_contract_version=1,
        status=LoopStatus.HUMAN_HOLD,
        accumulated_fields={"dock_count": 12, "refused_field": "x"},
        discovery_field_confidences={"dock_count": 0.92, "refused_field": 0.88},
        observed_field_sources={"dock_count": ["enrichment"], "refused_field": ["enrichment"]},
    )


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Real converge routers over an effective registry on the temp root."""
    monkeypatch.setenv("L9_ENVIRONMENT", "test")
    root = tmp_path / "store"
    base = _publish_base(root, TENANT)
    _publish_base(root, OTHER)
    runs = _Runs()
    registry = EffectiveDomainRegistry(
        DomainYamlReader(root, require_published=True), [TENANT, OTHER]
    )
    monkeypatch.setattr(converge, "_state_store", runs)
    monkeypatch.setattr(converge, "_domain_specs", registry)
    app = FastAPI()
    app.include_router(converge.router)
    app.dependency_overrides[verify_api_key] = lambda: None
    return {"app": app, "root": root, "runs": runs, "base": base, "tmp": tmp_path}


async def _call(api: dict[str, Any], method: str, path: str, body: Any = None) -> Any:
    transport = ASGITransport(app=api["app"])
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, path, json=body)


async def _cli(*argv: str) -> dict[str, Any]:
    """Run one operator command on this event loop, as ``main`` would."""
    return await operator._run(operator.build_parser().parse_args(list(argv)))


async def _ledger() -> list[pg_store.SchemaProposalRecord]:
    async with pg_store.get_session() as session:
        result = await session.execute(select(pg_store.SchemaProposalRecord))
        return list(result.scalars().all())


def _approve(fields: dict[str, bool], node_label: str = "Facility") -> dict[str, Any]:
    return {
        "reviewed_by": REVIEWER,
        "decisions": [
            {"node_label": node_label, "field_name": name, "approved": approved}
            for name, approved in fields.items()
        ],
    }


async def test_governed_schema_evolution_replays_end_to_end(db, api) -> None:
    root: Path = api["root"]
    tmp: Path = api["tmp"]
    base: bytes = api["base"]
    base_sha = _digest(base)
    reader = DomainYamlReader(root, require_published=True)
    before = reader.load(TENANT)
    base_receipt = json.loads(
        (root / TENANT / "revisions" / base_sha / "receipt.json").read_bytes()
    )
    pointer = _pointer(root)

    # G01 -- discovery: a held, owner-bound run yields a proposal; nothing moves.
    await api["runs"].save(_held_run("run-approve", digest=base_sha))
    listed = await _call(api, "GET", f"/v1/converge/proposals/{TENANT}")
    assert listed.status_code == 200, listed.text
    proposal = listed.json()["proposals"][0]
    assert proposal["discovery_spec_sha256"] == base_sha
    assert {f["field_name"] for f in proposal["proposal"]["proposed_fields"]} == {
        "dock_count",
        "refused_field",
    }
    after = DomainYamlReader(root, require_published=True).load(TENANT)
    assert _pointer(root) == pointer
    assert (after.source_sha256, after.raw_spec) == (before.source_sha256, before.raw_spec)
    assert await _ledger() == []

    # Explicit decision: one approve, one reject, persisted in the real ledger.
    decided = await _call(
        api,
        "POST",
        "/v1/converge/run-approve/approve",
        _approve({"dock_count": True, "refused_field": False}),
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["publication_status"] == "awaiting_operator_publication"
    assert decided.json()["persisted"] == 2
    assert _pointer(root) == pointer  # approval is audit, never activation
    rows = {r.field_name: r for r in await _ledger()}
    assert rows["dock_count"].approval_status == "approved"
    assert rows["refused_field"].approval_status == "rejected"
    assert {(r.node_label, r.discovery_spec_sha256, r.reviewed_by) for r in rows.values()} == {
        ("Facility", base_sha, REVIEWER)
    }

    # Visibility and handoff: the operator CLI lists the approved batch and
    # resolves its discovery digest to the retained revision to materialize from.
    view = await _cli("proposals", "--tenant", TENANT, "--domain", TENANT, "--root", str(root))
    assert view["status"] == "audit_only_not_effective"
    assert view["effective_sha256"] == base_sha
    assert Path(view["effective_spec_path"]).read_bytes() == base
    assert view["approved_count"] == 1
    (batch,) = view["approved_batches"]
    assert batch["batch_run_id"] == "run-approve"
    assert batch["fields"] == ["dock_count"]
    assert batch["node_labels"] == ["Facility"]
    assert batch["owner_bound"] is True
    discovery_path = batch["discovery_spec_path"]
    assert Path(discovery_path).read_bytes() == base

    # Materialization from the real ledger: a candidate only, pointer unchanged.
    base_path = tmp / "review" / "base.yaml"
    base_path.parent.mkdir()
    base_path.write_bytes(base)
    candidate_path = tmp / "review" / "candidate.yaml"
    made = await _cli(
        "materialize-approved",
        "--base-spec",
        str(base_path),
        "--tenant",
        TENANT,
        "--domain",
        TENANT,
        "--node-label",
        "Facility",
        "--discovery-spec",
        discovery_path,
        "--batch-run-id",
        "run-approve",
        "--output",
        str(candidate_path),
    )
    candidate = candidate_path.read_bytes()
    assert made["status"] == "candidate_only_requires_exact_byte_review"
    assert made["sha256"] == _digest(candidate)
    assert [tuple(key) for key in made["applied_field_keys"]] == [("Facility", "dock_count")]
    assert _pointer(root) == pointer
    names = {p["name"] for p in yaml.safe_load(candidate)["ontology"]["nodes"][0]["properties"]}
    assert "dock_count" in names and "refused_field" not in names

    # G03 -- stale review evidence: a digest that is not the exact candidate bytes.
    with pytest.raises(ValueError, match="Reviewed input digest"):
        await _cli(
            "publish",
            "--root",
            str(root),
            "--tenant",
            TENANT,
            "--spec",
            str(candidate_path),
            "--reviewed-input-sha256",
            base_sha,
            "--reviewed-by",
            REVIEWER,
            "--approval-ref",
            "test-fixture-only/l3-review",
            "--expected-previous-sha256",
            base_sha,
        )
    assert _pointer(root) == pointer

    # G04 -- exact-byte reviewed publication.
    published = await _cli(
        "publish",
        "--root",
        str(root),
        "--tenant",
        TENANT,
        "--spec",
        str(candidate_path),
        "--reviewed-input-sha256",
        _digest(candidate),
        "--reviewed-by",
        REVIEWER,
        "--approval-ref",
        "test-fixture-only/l3-review",
        "--approval-batch",
        "run-approve",
        "--expected-previous-sha256",
        base_sha,
    )
    receipt = published["receipt"]
    new_sha = _digest(candidate)
    assert receipt["sha256"] == receipt["reviewed_input_sha256"] == new_sha
    assert receipt["reviewed_by"] == REVIEWER
    assert receipt["approval_ref"] == "test-fixture-only/l3-review"
    assert receipt["previous_sha256"] == base_sha
    assert receipt["approval_batches"] == ["run-approve"]
    revision = root / TENANT / "revisions" / new_sha
    assert sorted(p.name for p in revision.iterdir()) == ["receipt.json", "spec.yaml"]
    assert (revision / "spec.yaml").read_bytes() == candidate
    assert json.loads((revision / "receipt.json").read_bytes()) == receipt

    # G06 -- reader reload reads the exact published bytes; seeded audit rows
    # (an approved batch nobody published) change nothing.
    effective = await _cli("show-effective", "--root", str(root), "--tenant", TENANT)
    assert effective["source_sha256"] == new_sha
    reloaded = DomainYamlReader(root, require_published=True).load(TENANT)
    assert reloaded.source_sha256 == new_sha
    assert reloaded.raw_spec == yaml.safe_load(candidate)
    await pg_store.persist_schema_proposal_batch(
        tenant_id=TENANT,
        domain=TENANT,
        batch_run_id="seeded-unpublished",
        reviewed_by=REVIEWER,
        decisions=[
            {
                "node_label": "Facility",
                "discovery_spec_sha256": base_sha,
                "ownership_contract_version": 1,
                "field_name": "seeded_only_field",
                "field_type": "string",
                "source": "enrichment",
                "fill_rate": 1.0,
                "avg_confidence": 0.99,
                "approved": True,
            }
        ],
    )
    seeded = DomainYamlReader(root, require_published=True).load(TENANT)
    assert (seeded.source_sha256, seeded.raw_spec) == (new_sha, reloaded.raw_spec)
    assert "seeded_only_field" not in seeded.node_schemas["Facility"].properties
    registry_view = converge._domain_specs[TENANT]
    assert registry_view == reloaded.raw_spec

    # G07 -- rollback through the CLI restores the prior revision and receipt.
    rolled = await _cli(
        "rollback",
        "--root",
        str(root),
        "--tenant",
        TENANT,
        "--sha256",
        base_sha,
        "--expected-previous-sha256",
        new_sha,
    )
    assert rolled["status"] == "restored_original_approved_revision"
    assert rolled["receipt"] == base_receipt  # original review evidence, unrewritten
    restored = DomainYamlReader(root, require_published=True).load(TENANT)
    assert restored.source_sha256 == base_sha
    assert restored.raw_spec == yaml.safe_load(base)


@pytest.mark.parametrize(
    ("case", "run", "body", "status"),
    [
        # wrong node: the decision names a node that is not the recorded owner
        ("node", {}, _approve({"dock_count": True}, node_label="Ghost"), 422),
        # wrong owner: the run is bound to a node the published spec lacks
        ("owner", {"node_label": "Ghost"}, _approve({"dock_count": True}, "Ghost"), 409),
        # wrong digest: the run's discovery artifact is not the effective one
        ("digest", {"digest": "f" * 64}, _approve({"dock_count": True}), 409),
        # wrong domain: alpha's discovery artifact replayed under tenant beta
        ("domain", {"domain": OTHER}, _approve({"dock_count": True}), 409),
    ],
)
async def test_wrong_binding_approval_is_refused_without_moving_pointer(
    db, api, case, run, body, status
) -> None:
    """G02: owner, domain, node and digest each bind the approval."""
    root: Path = api["root"]
    before = _tree(root)
    state = _held_run(
        f"run-{case}",
        digest=run.get("digest", _digest(api["base"])),
        node_label=run.get("node_label", "Facility"),
        domain=run.get("domain", TENANT),
    )
    await api["runs"].save(state)
    response = await _call(api, "POST", f"/v1/converge/run-{case}/approve", body)
    assert response.status_code == status, response.text
    assert _tree(root) == before
    assert await _ledger() == []
    stored = await api["runs"].load(f"run-{case}")
    assert stored is not None and stored.status == LoopStatus.HUMAN_HOLD


async def test_rejected_or_stale_approval_never_materializes_or_publishes(db, api) -> None:
    """G03: a rejected batch or changed discovery evidence refuses; pointer holds."""
    root: Path = api["root"]
    tmp: Path = api["tmp"]
    base: bytes = api["base"]
    base_sha = _digest(base)
    await api["runs"].save(_held_run("run-rejected", digest=base_sha))
    refused = await _call(
        api,
        "POST",
        "/v1/converge/run-rejected/approve",
        _approve({"dock_count": False, "refused_field": False}),
    )
    assert refused.status_code == 200, refused.text
    assert refused.json()["publication_status"] == "unchanged"
    before = _tree(root)
    review = tmp / "review"
    review.mkdir()
    (review / "base.yaml").write_bytes(base)
    (review / "discovery.yaml").write_bytes(base)
    stale = yaml.safe_load(base)
    stale["version"] = "1.0.1"
    (review / "stale-discovery.yaml").write_bytes(
        yaml.safe_dump(stale, sort_keys=False, allow_unicode=True).encode()
    )

    def materialize(batch: str, discovery: str, output: str) -> Any:
        return _cli(
            "materialize-approved",
            "--base-spec",
            str(review / "base.yaml"),
            "--tenant",
            TENANT,
            "--domain",
            TENANT,
            "--discovery-spec",
            str(review / discovery),
            "--batch-run-id",
            batch,
            "--output",
            str(review / output),
        )

    with pytest.raises(ValueError, match="no approved audit records"):
        await materialize("run-rejected", "discovery.yaml", "rejected.yaml")
    assert not (review / "rejected.yaml").exists()

    # Stale: an approved batch whose exact discovery bytes are not supplied.
    await api["runs"].save(_held_run("run-stale", digest=base_sha))
    approved = await _call(
        api, "POST", "/v1/converge/run-stale/approve", _approve({"dock_count": True})
    )
    assert approved.status_code == 200, approved.text
    with pytest.raises(ValueError, match="discovery spec artifact"):
        await materialize("run-stale", "stale-discovery.yaml", "stale.yaml")
    assert not (review / "stale.yaml").exists()

    # Stale pointer: a reviewed candidate published against a moved predecessor.
    made = await materialize("run-stale", "discovery.yaml", "candidate.yaml")
    candidate = (review / "candidate.yaml").read_bytes()
    with pytest.raises(ValueError, match="Compare-and-swap"):
        await _cli(
            "publish",
            "--root",
            str(root),
            "--tenant",
            TENANT,
            "--spec",
            str(review / "candidate.yaml"),
            "--reviewed-input-sha256",
            made["sha256"],
            "--reviewed-by",
            REVIEWER,
            "--approval-ref",
            "test-fixture-only/stale",
            "--expected-previous-sha256",
            _digest(candidate),
        )
    assert _tree(root) == before


async def test_publish_refuses_a_receipt_citing_unapproved_ledger_evidence(db, api) -> None:
    """G03, publish side: a cited batch must be approved ledger evidence for these bytes.

    Rejected, never-recorded, stale (discovered against bytes this store never
    published) and not-carried (approved field absent from the reviewed bytes)
    batches each refuse before anything is written; the store is byte-identical.
    """
    root: Path = api["root"]
    base: bytes = api["base"]
    base_sha = _digest(base)
    await api["runs"].save(_held_run("run-ok", digest=base_sha))
    ok = await _call(api, "POST", "/v1/converge/run-ok/approve", _approve({"dock_count": True}))
    assert ok.status_code == 200, ok.text
    await api["runs"].save(_held_run("run-no", digest=base_sha))
    no = await _call(
        api,
        "POST",
        "/v1/converge/run-no/approve",
        _approve({"dock_count": False, "refused_field": False}),
    )
    assert no.status_code == 200, no.text
    await pg_store.persist_schema_proposal_batch(
        tenant_id=TENANT,
        domain=TENANT,
        batch_run_id="run-stale",
        reviewed_by=REVIEWER,
        decisions=[
            {
                "node_label": "Facility",
                "discovery_spec_sha256": "e" * 64,  # never published by this store
                "ownership_contract_version": 1,
                "field_name": "dock_count",
                "field_type": "integer",
                "source": "enrichment",
                "fill_rate": 1.0,
                "avg_confidence": 0.95,
                "approved": True,
            }
        ],
    )
    review = api["tmp"] / "review"
    review.mkdir()
    (review / "base.yaml").write_bytes(base)
    made = await _cli(
        "materialize-approved",
        "--base-spec",
        str(review / "base.yaml"),
        "--tenant",
        TENANT,
        "--domain",
        TENANT,
        "--discovery-spec",
        str(root / TENANT / "revisions" / base_sha / "spec.yaml"),
        "--batch-run-id",
        "run-ok",
        "--output",
        str(review / "candidate.yaml"),
    )
    before = _tree(root)

    def publish(spec: Path, digest: str, batch: str) -> Any:
        return _cli(
            "publish",
            "--root",
            str(root),
            "--tenant",
            TENANT,
            "--spec",
            str(spec),
            "--reviewed-input-sha256",
            digest,
            "--reviewed-by",
            REVIEWER,
            "--approval-ref",
            "test-fixture-only/cited",
            "--approval-batch",
            batch,
            "--expected-previous-sha256",
            base_sha,
        )

    candidate = review / "candidate.yaml"
    for batch, reason in (
        ("run-no", "no approved ledger records"),  # rejected
        ("never-recorded", "no approved ledger records"),
        ("run-stale", "never published"),
    ):
        with pytest.raises(ValueError, match=reason):
            await publish(candidate, made["sha256"], batch)
        assert _tree(root) == before
    # Approved batch, but the reviewed bytes do not carry its decision.
    unchanged = review / "unchanged.yaml"
    unchanged.write_bytes(_spec(TENANT, "1.0.1"))
    with pytest.raises(ValueError, match="not present with its approved type"):
        await publish(unchanged, _digest(unchanged.read_bytes()), "run-ok")
    assert _tree(root) == before

    receipt = (await publish(candidate, made["sha256"], "run-ok"))["receipt"]
    assert receipt["approval_batches"] == ["run-ok"]


async def test_two_publishers_one_predecessor_exactly_one_wins(db, api) -> None:
    """G05: two operator processes observed one current.json; the CAS admits exactly one."""
    root: Path = api["root"]
    base_sha = _digest(api["base"])
    review = api["tmp"] / "review"
    review.mkdir()
    paths = []
    for version in ("1.1.0", "1.2.0"):
        value = _spec(TENANT, version)
        path = review / f"{version}.yaml"
        path.write_bytes(value)
        paths.append((path, _digest(value)))

    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])),
    }

    def publish(path: Path, digest: str) -> subprocess.CompletedProcess[str]:
        # Two separate operator processes, as two real publishers would be.
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.domain_spec_operator",
                "publish",
                "--root",
                str(root),
                "--tenant",
                TENANT,
                "--spec",
                str(path),
                "--reviewed-input-sha256",
                digest,
                "--reviewed-by",
                REVIEWER,
                "--approval-ref",
                f"test-fixture-only/{digest[:8]}",
                "--expected-previous-sha256",
                base_sha,
            ],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    results = await asyncio.gather(*(asyncio.to_thread(publish, p, d) for p, d in paths))
    codes = [result.returncode for result in results]
    assert sorted(codes) == [0, 2], [result.stderr for result in results]
    refusal = json.loads(results[codes.index(2)].stderr.strip().splitlines()[-1])
    assert refusal["status"] == "refused"
    assert "Compare-and-swap" in refusal["error"]  # the loser reached the CAS
    winner = paths[codes.index(0)][1]
    loser = paths[codes.index(2)][1]
    assert json.loads(_pointer(root))["sha256"] == winner
    assert not (root / TENANT / "revisions" / loser).exists()
    assert DomainYamlReader(root, require_published=True).load(TENANT).source_sha256 == winner


def test_standalone_cli_binds_the_audit_ledger_itself() -> None:
    """A separate operator process has no API startup; the CLI binds DATABASE_URL.

    On ``main`` before this lane, every ledger command failed here with
    ``RuntimeError: operation failed`` because ``pg_store`` was never bound.
    """
    if not DB_URL:
        skip_or_fail_unavailable("EIE_TEST_DATABASE_URL not set")

    async def seed() -> None:
        pg_store.init_engine(DB_URL, pool_size=1, max_overflow=0)
        try:
            assert pg_store._engine is not None
            async with pg_store._engine.begin() as conn:
                await conn.run_sync(pg_store.Base.metadata.drop_all)
                await conn.run_sync(pg_store.Base.metadata.create_all)
            await pg_store.save_schema_proposal(
                TENANT,
                TENANT,
                "cli-batch",
                "dock_count",
                "integer",
                "enrichment",
                0.9,
                0.9,
                node_label="Facility",
                discovery_spec_sha256="a" * 64,
                ownership_contract_version=1,
            )
        finally:
            await pg_store.close_engine()

    try:
        asyncio.run(seed())
    except OSError as exc:
        skip_or_fail_unavailable(f"PostgreSQL unreachable: {exc}")
    env = {
        **os.environ,
        "DATABASE_URL": DB_URL,
        "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])),
    }
    completed = subprocess.run(
        [sys.executable, "-m", "scripts.domain_spec_operator", "proposals"]
        + ["--tenant", TENANT, "--domain", TENANT],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    out = json.loads(completed.stdout)  # stdout is exactly the one result line
    assert out["status"] == "audit_only_not_effective"
    assert out["pending_count"] == 1
    assert out["proposals"][0]["field_name"] == "dock_count"
    assert out["proposals"][0]["approval_status"] == "pending"
    assert out["approved_batches"] == []
    assert DB_URL not in completed.stdout + completed.stderr  # never echoed
