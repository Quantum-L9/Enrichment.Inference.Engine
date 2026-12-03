"""L3 HOLDs: neither side writer reaches the effective native publication root.

``docs/runbooks/native-domain-publication.md`` (separate writer/action
inventory) holds two surfaces outside the effective-spec supply chain:

* ``SchemaPromotionWorker`` -- a threshold-only KB writer. It is never enabled;
  driven directly here against a temp KB root, it must leave the published
  root byte-identical (G08).
* ``handle_schema_proposal`` (SDK ``schema-proposal``) -- acknowledgement only.
  Its reply must never carry approval or publication status, and it must touch
  neither the audit ledger nor the publication workflow (G09).

Reviewer strings are test fixtures, not approvals.

L9_META:
  tier: 2
  authority: eie-capability-realization-l3
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import yaml

from app.engines.domain_yaml_reader import DomainYamlReader
from app.services import chassis_handlers, domain_spec_workflow, pg_store
from app.services.workers.schema_promotion_worker import (
    CONSUMER_GROUP,
    DISCOVERED_STREAM,
    PROMOTED_STREAM,
    SchemaPromotionWorker,
)

pytestmark = pytest.mark.unit

REPO = Path(__file__).parents[2]
TENANT = "alpha"

_FORBIDDEN_REPLY_KEYS = {
    "approved",
    "approval_status",
    "approval_ref",
    "reviewed_by",
    "reviewed_at",
    "publication_status",
    "published",
    "sha256",
    "source_sha256",
    "current",
    "version",
    "new_version",
    "receipt",
}


def _publish(root: Path) -> str:
    raw = yaml.safe_load((REPO / "domains/plasticos/spec.yaml").read_bytes())
    raw["name"] = TENANT
    raw["version"] = "1.0.0"
    value = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True).encode()
    digest = hashlib.sha256(value).hexdigest()
    domain_spec_workflow.publish_effective_spec(
        root,
        TENANT,
        value,
        reviewed_input_sha256=digest,
        reviewed_by="Fixture Reviewer",
        approval_ref="test-fixture-only/holds",
    )
    return digest


def _tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _discovered(**payload: Any) -> dict[str, str]:
    return {"payload": json.dumps(payload)}


async def test_promotion_worker_never_touches_the_effective_root(tmp_path: Path) -> None:
    """G08: a qualifying promotion writes its own KB root, never the publication store."""
    published = tmp_path / "published"
    kb_root = tmp_path / "kb"
    digest = _publish(published)
    before = _tree(published)

    worker = SchemaPromotionWorker(
        SimpleNamespace(
            redis_url="redis://unused",
            schema_promotion_min_confidence=0.75,
            schema_promotion_min_coverage=10,
        ),
        kb_root=kb_root,
    )
    redis = SimpleNamespace(xack=AsyncMock(), xadd=AsyncMock())
    worker._redis = redis  # driven directly: start()/run() are never called
    await worker._handle_message(
        "1-0",
        _discovered(
            field_name="dock_count",
            domain=TENANT,
            avg_confidence=0.95,
            entity_coverage=50,
            field_type="integer",
            sample_values=[1, 2, 3],
        ),
    )
    # Below threshold: acknowledged, never written.
    await worker._handle_message(
        "2-0",
        _discovered(field_name="weak", domain=TENANT, avg_confidence=0.1, entity_coverage=1),
    )

    promoted = yaml.safe_load((kb_root / TENANT / "schema.yaml").read_text())
    assert set(promoted["fields"]) == {"dock_count"}
    assert promoted["fields"]["dock_count"]["auto_promoted"] is True
    redis.xadd.assert_awaited_once()
    assert redis.xadd.await_args.args[0] == PROMOTED_STREAM
    assert [call.args for call in redis.xack.await_args_list] == [
        (DISCOVERED_STREAM, CONSUMER_GROUP, "1-0"),
        (DISCOVERED_STREAM, CONSUMER_GROUP, "2-0"),
    ]

    # The effective native root is byte- and mtime-identical, and the reader
    # still serves exactly the reviewed revision without the promoted field.
    assert _tree(published) == before
    config = DomainYamlReader(published, require_published=True).load(TENANT)
    assert config.source_sha256 == digest
    assert "dock_count" not in config.node_schemas["Facility"].properties


def test_promotion_worker_is_not_started_by_the_application() -> None:
    """G08: nothing in app/ or scripts/ constructs or starts the worker."""
    offenders: list[str] = []
    for base in ("app", "scripts"):
        for path in sorted((REPO / base).rglob("*.py")):
            relative = str(path.relative_to(REPO))
            # Package initializers are scanned too; only the class itself is exempt.
            if relative == "app/services/workers/schema_promotion_worker.py":
                continue
            if re.search(r"\bSchemaPromotionWorker\s*\(", path.read_text(encoding="utf-8")):
                offenders.append(relative)
    assert offenders == []


@pytest.mark.parametrize(
    "payload",
    [
        {"proposed_fields": [{"field_name": "dock_count", "field_type": "integer"}]},
        {
            "proposed_fields": [{"field_name": "dock_count"}],
            "approved": True,
            "approval_status": "approved",
            "publication_status": "published",
            "reviewed_by": "Injected Reviewer",
            "sha256": "a" * 64,
            "tenant_id": "other-tenant",
            "packet_id": "pkt-1",
        },
        {},
    ],
)
async def test_schema_proposal_reply_is_acknowledgement_only(
    payload: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """G09: the reply never carries approval or publication status."""

    calls: list[str] = []

    def guard(name: str, *, is_async: bool) -> Any:
        # Match each writer's own calling convention: a sync stub raises on the
        # call itself, so an unawaited call cannot slip through as a coroutine.
        def sync_guard(*_args: Any, **_kwargs: Any) -> Any:
            calls.append(name)
            raise AssertionError(f"schema-proposal must not reach {name}")

        async def async_guard(*_args: Any, **_kwargs: Any) -> Any:
            calls.append(name)
            raise AssertionError(f"schema-proposal must not reach {name}")

        return async_guard if is_async else sync_guard

    for name in (
        "save_schema_proposal",
        "persist_schema_proposal_batch",
        "approve_schema_proposal",
    ):
        monkeypatch.setattr(pg_store, name, guard(name, is_async=True))
    monkeypatch.setattr(
        domain_spec_workflow, "approve_and_publish", guard("approve", is_async=True)
    )
    for name in ("publish_effective_spec", "rollback_effective_spec"):
        monkeypatch.setattr(domain_spec_workflow, name, guard(name, is_async=False))

    reply = await chassis_handlers.handle_schema_proposal(TENANT, payload)

    assert set(reply) == {"status", "tenant_id", "field_count", "packet_id"}
    assert reply["status"] == "received"
    assert reply["tenant_id"] == TENANT  # EIE-SEC-01: payload tenant is no override
    assert reply["field_count"] == len(payload.get("proposed_fields", []))
    assert not set(reply) & _FORBIDDEN_REPLY_KEYS
    assert "approv" not in json.dumps(reply).lower()
    assert "publish" not in json.dumps(reply).lower()
    assert calls == []
