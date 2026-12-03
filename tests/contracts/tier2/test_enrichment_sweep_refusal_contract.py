"""Contract: docs/contracts/enrichment-sweep.md section 7 (Refusals).

"Both actions raise (the SDK answers a `failure` packet) with a message that
begins with the code." Every code in the section 7 table is checked through the
SDK's own failure-packet builder with internal errors hidden, as EIE runs: the
caller must receive that code, never just the exception's class name.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from constellation_node_sdk.runtime.execution import create_error_transport_packet
from constellation_node_sdk.transport import create_transport_packet

from app.engines.enrichment_sweep import SweepRefusedError

DOC = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "enrichment-sweep.md"


def _section_7_codes() -> list[str]:
    text = DOC.read_text()
    section = text.split("## 7. Refusals", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| `([a-z_]+)` \|", section, flags=re.MULTILINE)


CODES = _section_7_codes()


def test_the_contract_names_the_refusal_codes() -> None:
    assert set(CODES) >= {
        "disabled",
        "invalid_request",
        "cartridge_unavailable",
        "sweep_store_unavailable",
        "sweep_not_found",
    }


@pytest.mark.parametrize("code", CODES)
def test_every_section_7_refusal_reaches_the_caller_beginning_with_its_code(code: str) -> None:
    request = create_transport_packet(
        action="enrichment-sweep-results",
        payload={"sweep_id": "s"},
        tenant="tenant-a",
        destination_node="enrichment-engine",
        source_node="gate",
        reply_to="gate",
    )
    failure = create_error_transport_packet(
        request,
        SweepRefusedError(code, "detail"),
        node_name="enrichment-engine",
        expose_internal_errors=False,
    )
    assert failure.header.packet_type == "failure"
    assert failure.payload["error"] == code
    assert str(failure.payload["message"]).startswith(code)
