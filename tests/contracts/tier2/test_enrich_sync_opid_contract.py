"""Tier-2 contract: `enrich-and-sync` keeps the operation id and its declared shape.

Lane spec docs/campaigns/last-mile-11-30-26/lanes/ENRICH-SYNC-OPID.md.

1. D-7: side effects key on the transport header's ``packet_id``. A direct
   ``enrich`` call already does (tests/contracts/test_side_effect_coordinator_bound.py);
   ``enrich-and-sync`` must hand the packet through so the same id reaches the
   coordinator, never ``None``.
2. The action returns ``EnrichResponse``
   (docs/contracts/agents/tool-schemas/enrich-contact.schema.json ``x-returns``),
   whose published schema is closed (``additionalProperties: false``,
   docs/contracts/api/openapi.yaml). The answer carries no undeclared key.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import jsonschema
import pytest
import yaml
from constellation_node_sdk.runtime.execution import _invoke_handler

from app.engines import handlers
from app.engines.orchestration_layer import _make_enrich_and_sync_handler
from app.models.schemas import EnrichResponse

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
OPENAPI = REPO / "docs" / "contracts" / "api" / "openapi.yaml"
TOOL_SCHEMA = REPO / "docs" / "contracts" / "agents" / "tool-schemas" / "enrich-contact.schema.json"

ANSWER = EnrichResponse(
    state="completed", fields={"name": "Acme", "city": "Austin"}, confidence=0.9
)
PAYLOAD: dict[str, Any] = {
    "entity_id": "res.partner:1",
    "entity": {"id": "res.partner:1", "name": "Acme"},
    "object_type": "Account",
    "objective": "Fill the record",
    "packet_id": "spoofed-by-the-caller",
}


def _sdk_packet(packet_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        tenant=SimpleNamespace(org_id="acme"),
        payload=dict(PAYLOAD),
        header=SimpleNamespace(packet_id=packet_id),
    )


async def _enrich_and_sync(answer: EnrichResponse) -> tuple[dict[str, Any], AsyncMock]:
    commit = AsyncMock()
    handler = _make_enrich_and_sync_handler(MagicMock(), MagicMock())
    with (
        patch.object(handlers, "enrich_entity", AsyncMock(return_value=answer)),
        patch(
            "app.services.side_effect_coordinator.SideEffectCoordinator.commit_after_enrich",
            commit,
        ),
    ):
        result = await _invoke_handler(handler, _sdk_packet("hdr-123"))
    assert isinstance(result, dict)
    return result, commit


def _honour_nullable(node: Any) -> Any:
    """Read the document's ``nullable: true`` as the null it declares.

    The document says ``openapi: 3.1.0`` but marks nullable members with the 3.0
    keyword, which a JSON Schema validator ignores. Every such member is rewritten
    to the 3.1 spelling (``type: [<type>, "null"]``); nothing else changes, so the
    closed member set is checked exactly as published.
    """
    if isinstance(node, list):
        return [_honour_nullable(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {key: _honour_nullable(value) for key, value in node.items() if key != "nullable"}
    if node.get("nullable") is True and isinstance(out.get("type"), str):
        out["type"] = [out["type"], "null"]
    return out


def _published_enrich_response() -> dict[str, Any]:
    spec = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    schema = spec["components"]["schemas"]["EnrichResponse"]
    assert schema.get("additionalProperties") is False
    return _honour_nullable(schema)


@pytest.mark.asyncio
async def test_enrich_and_sync_keys_side_effects_on_the_header_packet_id() -> None:
    """Fails on main: the composite dropped the packet, so the id was ``None``."""
    _, commit = await _enrich_and_sync(ANSWER)
    commit.assert_awaited_once()
    assert commit.await_args.kwargs["packet_id"] == "hdr-123"


@pytest.mark.asyncio
async def test_enrich_and_sync_answer_is_exactly_the_published_enrich_response() -> None:
    """Fails on main: the answer carried an undeclared ``side_effects`` key."""
    result, _ = await _enrich_and_sync(ANSWER)
    assert "side_effects" not in result
    assert result == ANSWER.model_dump()
    jsonschema.validate(result, _published_enrich_response())
    assert EnrichResponse.model_validate(result).model_dump() == result


@pytest.mark.asyncio
async def test_a_non_completed_answer_is_returned_unchanged_with_no_side_effect() -> None:
    failed = EnrichResponse(state="failed", fields={}, confidence=0.0)
    result, commit = await _enrich_and_sync(failed)
    commit.assert_not_awaited()
    assert result == failed.model_dump()
    jsonschema.validate(result, _published_enrich_response())


def test_the_action_declares_enrich_response_as_its_return() -> None:
    declared = json.loads(TOOL_SCHEMA.read_text(encoding="utf-8"))["x-returns"]
    assert declared.split()[0] == "EnrichResponse"
