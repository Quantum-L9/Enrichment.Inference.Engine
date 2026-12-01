"""Audit of PR #454 (lane L10-b) at head 4f2d1bb76cde.

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-b-extension-capture.md
(a key CEG refused with ``extension_property_rejected`` is not sent again; a bad
key must never refuse the whole row), CEG addendum A2 ("Omission" is safe), and
L9-UNKNOWN-001 (an unknown state is never coerced to a default value).

FINDING (red at 4f2d1bb): ``handlers._pending_graph_extensions`` catches every
exception from the extension-history read and returns an EMPTY history. The
empty history says "CEG refused no key", so a key CEG already refused is labelled
and sent again. CEG then refuses the whole row with extension_property_rejected,
and the row's declared enriched values are lost with it. The router's own
support check fails closed on the same kind of read error ("unknown support is
no support", ``PacketRouter._extensions_supported``); the history read must too:
while EIE cannot read which keys CEG refused, it sends no extension key (A2:
omission leaves CEG's captured values untouched) and still sends the declared
values.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import pg_store
from tests.unit.test_extension_capture_send import ROW_ID, SPEC, TENANT, _admitted, _v2

pytestmark = pytest.mark.unit


async def _field_set_with_unreadable_history(result: dict[str, Any]) -> dict[str, Any]:
    from app.engines.handlers import converge_graph_fields

    with (
        patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value={})),
        patch.object(pg_store, "_engine", MagicMock()),
        patch.object(
            pg_store,
            "graph_sync_extension_history",
            new=AsyncMock(side_effect=RuntimeError("history read failed")),
        ),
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
            include_graph_only=True,
        )


@pytest.mark.asyncio
async def test_finding_an_unreadable_extension_history_sends_no_extension_key() -> None:
    """FINDING (red at 4f2d1bb): unknown refusal history must not mean "nothing refused"."""
    fields = await _field_set_with_unreadable_history(
        _v2(city=_admitted("Austin"), fleet_size=_admitted(12, 0.6))
    )
    # The declared enriched value still goes: only the extension keys are withheld.
    assert fields["city"] == "Austin"
    assert fields["city_provenance"] == "enriched"
    # fleet_size may be a key CEG already refused; EIE cannot tell, so it is not sent.
    assert "fleet_size_provenance" not in fields, (
        "an extension key was labelled while the refusal history was unreadable"
    )
    assert "fleet_size_confidence" not in fields
