"""Operator CLI proposal visibility and reader-reload handoff, without a live DB.

The real-PostgreSQL replay is ``tests/integration/test_schema_evolution_flow_pg.py``;
these pin the read-only shape offline. Reviewer strings are fixtures only.

L9_META:
  tier: 2
  authority: eie-capability-realization-l3
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import yaml

from app.services import domain_spec_workflow as workflow
from app.services import pg_store
from scripts import domain_spec_operator as operator

pytestmark = pytest.mark.unit

REPO = Path(__file__).parents[2]
TENANT = "alpha"


def _publish(root: Path) -> bytes:
    raw = yaml.safe_load((REPO / "domains/plasticos/spec.yaml").read_bytes())
    raw["name"] = TENANT
    raw["version"] = "1.0.0"
    value = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True).encode()
    workflow.publish_effective_spec(
        root,
        TENANT,
        value,
        reviewed_input_sha256=hashlib.sha256(value).hexdigest(),
        reviewed_by="Fixture Reviewer",
        approval_ref="test-fixture-only/visibility",
    )
    return value


def _row(field: str, status: str, digest: str, **changes: Any) -> SimpleNamespace:
    reviewed = status != "pending"
    return SimpleNamespace(
        **{
            "tenant_id": TENANT,
            "domain": TENANT,
            "batch_run_id": "batch-1",
            "node_label": "Facility",
            "field_name": field,
            "field_type": "integer",
            "source": "enrichment",
            "fill_rate": Decimal("0.9000"),
            "avg_confidence": Decimal("0.8500"),
            "approval_status": status,
            "reviewed_by": "Fixture Reviewer" if reviewed else None,
            "reviewed_at": datetime(2026, 12, 1, tzinfo=UTC) if reviewed else None,
            "discovery_spec_sha256": digest,
            "ownership_contract_version": 1,
            **changes,
        }
    )


@pytest.fixture
def ledger(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Stand in for the ledger queries and keep the CLI from binding a database."""
    pending = AsyncMock(return_value=[])
    approved = AsyncMock(return_value=[])
    monkeypatch.setattr(pg_store, "get_pending_schema_proposals", pending)
    monkeypatch.setattr(pg_store, "get_approved_schema_proposals", approved)
    monkeypatch.setattr(pg_store, "_session_factory", object())
    return SimpleNamespace(pending=pending, approved=approved)


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, Any]]:
    code = operator.main(list(argv))
    captured = capsys.readouterr()
    if code == 0:
        return code, json.loads(captured.out)  # stdout is exactly one JSON line
    assert captured.out == ""
    return code, json.loads(captured.err.strip().splitlines()[-1])


def test_proposals_lists_audit_rows_and_resolves_materialize_handoff(
    tmp_path: Path, ledger: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "store"
    base = _publish(root)
    digest = hashlib.sha256(base).hexdigest()
    ledger.pending.return_value = [_row("fresh_field", "pending", digest, batch_run_id="b-2")]
    ledger.approved.return_value = [
        _row("dock_count", "approved", digest),
        _row("legacy", "approved", None, node_label=None, ownership_contract_version=None),
    ]
    before = (root / TENANT / "current.json").read_bytes()

    code, out = _run(
        capsys, "proposals", "--tenant", TENANT, "--domain", TENANT, "--root", str(root)
    )

    assert code == 0
    assert out["status"] == "audit_only_not_effective"
    assert (out["pending_count"], out["approved_count"]) == (1, 2)
    assert out["effective_sha256"] == digest
    assert Path(out["effective_spec_path"]).read_bytes() == base
    by_field = {row["field_name"]: row for row in out["proposals"]}
    assert by_field["fresh_field"]["approval_status"] == "pending"
    assert by_field["dock_count"]["fill_rate"] == 0.9
    assert by_field["dock_count"]["owner_bound"] is True
    assert by_field["legacy"]["owner_bound"] is False
    (batch,) = out["approved_batches"]
    assert batch["batch_run_id"] == "batch-1"
    assert batch["owner_bound"] is False  # one legacy row taints the whole batch
    assert batch["discovery_spec_sha256"] == digest
    assert Path(batch["discovery_spec_path"]).read_bytes() == base
    assert (root / TENANT / "current.json").read_bytes() == before
    ledger.pending.assert_awaited_once_with(tenant_id=TENANT, domain=TENANT)


def test_proposals_reports_unretained_discovery_digest_as_absent(
    tmp_path: Path, ledger: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "store"
    _publish(root)
    ledger.approved.return_value = [_row("dock_count", "approved", "b" * 64)]
    code, out = _run(
        capsys, "proposals", "--tenant", TENANT, "--domain", TENANT, "--root", str(root)
    )
    assert code == 0
    assert out["approved_batches"][0]["discovery_spec_path"] is None


def test_proposals_requires_domain_equal_to_tenant(
    ledger: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _run(capsys, "proposals", "--tenant", TENANT, "--domain", "beta")
    assert code == 2
    assert out["status"] == "refused"
    ledger.pending.assert_not_awaited()


def test_show_effective_reloads_the_published_revision(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "store"
    base = _publish(root)
    code, out = _run(capsys, "show-effective", "--root", str(root), "--tenant", TENANT)
    assert code == 0
    assert out == {
        "status": "effective_published_revision",
        "tenant_id": TENANT,
        "version": "1.0.0",
        "source_sha256": hashlib.sha256(base).hexdigest(),
        "approval_ref": "test-fixture-only/visibility",
    }


def test_show_effective_never_falls_back_without_a_publication(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "store"
    root.mkdir()
    code, out = _run(capsys, "show-effective", "--root", str(root), "--tenant", TENANT)
    assert code == 2
    assert out["status"] == "refused"


def test_concurrent_in_process_calls_keep_stdout_routing(tmp_path: Path, capsys) -> None:
    """Each result reaches the real stdout, and sys.stdout is restored afterwards."""
    import sys
    from concurrent.futures import ThreadPoolExecutor

    root = tmp_path / "store"
    _publish(root)
    stdout = sys.stdout
    argv = ["show-effective", "--root", str(root), "--tenant", TENANT]
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda _: operator.main(argv), range(16)))
    assert codes == [0] * 16
    assert sys.stdout is stdout
    captured = capsys.readouterr()
    lines = captured.out.strip().splitlines()
    assert len(lines) == 16
    assert all(json.loads(line)["status"] == "effective_published_revision" for line in lines)
    assert "effective_published_revision" not in captured.err


def test_proposals_path_is_null_for_digestless_batch_and_rates_stay_strict_json(
    tmp_path: Path, ledger: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "store"
    _publish(root)
    ledger.approved.return_value = [
        _row(
            "legacy",
            "approved",
            None,
            node_label=None,
            ownership_contract_version=None,
            fill_rate=Decimal("NaN"),
        )
    ]
    code = operator.main(["proposals", "--tenant", TENANT, "--domain", TENANT, "--root", str(root)])
    raw = capsys.readouterr().out
    assert code == 0
    out = json.loads(raw, parse_constant=lambda name: pytest.fail(f"non-JSON {name}"))
    (batch,) = out["approved_batches"]
    assert batch["discovery_spec_sha256"] is None
    assert batch["discovery_spec_path"] is None
    assert out["proposals"][0]["fill_rate"] is None
    assert out["proposals"][0]["avg_confidence"] == 0.85


def test_help_reaches_stdout_while_another_call_holds_the_redirect(capsys) -> None:
    """--help is parsed outside any redirect window, so it is never sent to stderr."""
    with pytest.raises(SystemExit) as exit_info:
        operator.main(["--help"])
    assert exit_info.value.code == 0
    captured = capsys.readouterr()
    assert "proposals" in captured.out and "show-effective" in captured.out
    assert captured.err == ""


def test_inspection_views_take_no_lock_and_create_nothing(
    tmp_path: Path, ledger: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    """proposals --root and show-effective only read: no lock file is (re)created."""
    root = tmp_path / "store"
    base = _publish(root)
    digest = hashlib.sha256(base).hexdigest()
    ledger.approved.return_value = [_row("dock_count", "approved", digest)]
    lock = root / TENANT / ".publication.lock"
    lock.unlink()
    for argv in (
        ["proposals", "--tenant", TENANT, "--domain", TENANT, "--root", str(root)],
        ["show-effective", "--root", str(root), "--tenant", TENANT],
    ):
        assert operator.main(argv) == 0
        capsys.readouterr()
    assert not lock.exists()


def _publish_args(root: Path, spec: Path, digest: str, reviewer: str) -> list[str]:
    return [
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
        reviewer,
        "--approval-ref",
        "test-fixture-only/cited",
        "--approval-batch",
        "b-1",
    ]


def test_identical_effective_retry_needs_no_ledger_but_new_evidence_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A lost acknowledgement is recoverable during a ledger outage; nothing new is."""
    raw = yaml.safe_load((REPO / "domains/plasticos/spec.yaml").read_bytes())
    raw["name"] = TENANT
    raw["version"] = "1.0.0"
    value = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True).encode()
    digest = hashlib.sha256(value).hexdigest()
    root = tmp_path / "store"
    original = workflow.publish_effective_spec(
        root,
        TENANT,
        value,
        reviewed_input_sha256=digest,
        reviewed_by="Fixture Reviewer",
        approval_ref="test-fixture-only/cited",
        approval_batches=["b-1"],
    )
    spec = tmp_path / "candidate.yaml"
    spec.write_bytes(value)
    outage = AsyncMock(side_effect=ConnectionRefusedError("ledger down"))
    monkeypatch.setattr(pg_store, "get_approved_schema_proposals", outage)
    monkeypatch.setattr(pg_store, "_session_factory", object())

    code, out = _run(capsys, *_publish_args(root, spec, digest, "Fixture Reviewer"))
    assert code == 0
    assert out["receipt"] == original
    outage.assert_not_awaited()

    code, out = _run(capsys, *_publish_args(root, spec, digest, "Another Reviewer"))
    assert code == 2  # different evidence is not a retry: the ledger must answer
    outage.assert_awaited_once()
