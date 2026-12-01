"""Audit of PR #454 (lane L10-b) at head e24a5e38e6cc.

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-b-extension-capture.md
(*Acceptance*: "Toggle OFF: none sent"; a key CEG refused is not sent again;
*As built* limit 3: with an unreadable extension history "no extension key is
sent"), decision M-L10B-SCOPE (b) (every limit fails closed), and CEG
addendum A2 (a) (CEG refuses a row whole on ``extension_property_rejected``).

FINDING (red at e24a5e3): the ``X_provenance: enriched`` mark that turns an
undeclared ``X`` into an extension key (``packet_router.extension_keys``) is
documented as written "only by ``handlers.converge_graph_fields`` when the
run's graph-only toggle is ON". It is not the only writer. An admitted value
whose own name is ``X_provenance`` (a request schema may name it, a provider
may fill it) is a legacy undeclared value: ``sync_field_set.select`` passes it
through verbatim, so the durable field set carries ``X`` beside
``X_provenance: "enriched"`` without the labeller. The projection then sends
``X`` as an extension key:

* with the run's graph-only toggle OFF;
* while the extension history is unreadable (limit 3);
* when CEG already refused ``X`` with ``extension_property_rejected``, so the
  whole row, declared values included, is refused again.

The labeller must stay the only source of the mark, as it is the only source
of ``X_confidence`` (M-L10C-SCOPE): an admitted value named like an EIE
companion never passes through as one.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines.packet_router import extension_keys
from app.services import pg_store
from app.services.pg_store import ExtensionHistory
from tests.unit.test_extension_capture_send import (
    ROW_ID,
    SPEC,
    TENANT,
    _admitted,
    _contract,
    _project,
    _v2,
)

pytestmark = pytest.mark.unit


def _forged() -> dict[str, Any]:
    """A run that admitted ``city`` (declared) plus ``fleet_size`` and a value
    literally named ``fleet_size_provenance`` whose value is ``"enriched"``."""
    return _v2(
        city=_admitted("Austin"),
        fleet_size=_admitted(12),
        fleet_size_provenance=_admitted("enriched"),
    )


async def _graph_fields(
    result: dict[str, Any],
    *,
    toggle: bool,
    history: Any = None,
    history_error: Exception | None = None,
) -> dict[str, Any]:
    from app.engines.handlers import converge_graph_fields

    read = (
        AsyncMock(side_effect=history_error)
        if history_error is not None
        else AsyncMock(return_value=history or ExtensionHistory(pending={}, refused=frozenset()))
    )
    with (
        patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value={})),
        patch.object(pg_store, "_engine", MagicMock()),
        patch.object(pg_store, "graph_sync_extension_history", new=read),
    ):
        return await converge_graph_fields(
            tenant=TENANT,
            entity_id=ROW_ID,
            domain=TENANT,
            result=result,
            request_entity={},
            domain_spec=SPEC,
            node_label="Depot",
            shape=lambda _domain, values: values,
            include_graph_only=toggle,
        )


def _sent_on_wire(fields: dict[str, Any]) -> tuple[str, ...]:
    """What CEG would receive as extension keys once it supports A2."""
    return _project(fields, supported=True).extensions


@pytest.mark.asyncio
async def test_finding_toggle_off_sends_no_extension_key_even_for_an_admitted_mark() -> None:
    """Acceptance "Toggle OFF: none sent" holds whatever names the run admitted."""
    fields = await _graph_fields(_forged(), toggle=False)
    assert fields["city"] == "Austin"
    assert not extension_keys(fields, _contract().row_schema or {}), (
        "with the graph-only toggle OFF the field set carries an extension key "
        "marked by an admitted value, not by the labeller"
    )
    assert _sent_on_wire(fields) == ()


@pytest.mark.asyncio
async def test_finding_unreadable_history_sends_no_extension_key_even_for_an_admitted_mark() -> (
    None
):
    """As built limit 3: no extension key is sent while the history is unknown."""
    fields = await _graph_fields(
        _forged(), toggle=True, history_error=RuntimeError("history read failed")
    )
    assert fields["city_provenance"] == "enriched"
    assert _sent_on_wire(fields) == (), (
        "an extension key reached the wire while the refusal history was unreadable"
    )


@pytest.mark.asyncio
async def test_finding_a_key_ceg_refused_is_not_sent_again_via_an_admitted_mark() -> None:
    """A key CEG refused with extension_property_rejected never travels again."""
    refused = ExtensionHistory(pending={}, refused=frozenset({"fleet_size"}))
    fields = await _graph_fields(_forged(), toggle=True, history=refused)
    assert "fleet_size" not in _sent_on_wire(fields), (
        "a key CEG refused was sent again: CEG refuses the whole row, declared values included"
    )
