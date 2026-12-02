"""Tier-2 contract: the `enrich` graph leg on a two-writer endpoint (ENRICH-GRAPH-SKIP).

Contract: docs/contracts/data/graph_sync_intents.md *Enrich graph leg on a
two-writer endpoint*. The answer key, its value shape and the absent-key rule
are pinned here against the code, and the skip decision against the PlasticOS
spec the app loads (0.6.3 declares ``line_provenance``) and a legacy endpoint.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.engines import handlers
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import resolve_graph_sync_contract
from tests.unit.test_extension_capture_send import SPEC as DEPOT_SPEC

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
DOC = REPO / "docs" / "contracts" / "data" / "graph_sync_intents.md"
HEADING = "### Enrich graph leg on a two-writer endpoint"


def _section() -> str:
    text = DOC.read_text(encoding="utf-8")
    assert HEADING in text
    body = text.split(HEADING, 1)[1]
    return body.split("\n## ", 1)[0].split("\n### ", 1)[0]


def test_the_contract_names_the_key_its_shape_and_the_absent_key_rule() -> None:
    section = _section()
    assert '"graph_sync": {"status": "skipped", "reason": "graph_write_requires_converge"}' in (
        section
    )
    assert "An absent\n`graph_sync` key means the graph leg ran as before." in section
    assert "no intent row is recorded and nothing is sent" in section
    assert "production never ran two-writer" in section


def test_the_code_reason_is_the_documented_reason() -> None:
    assert handlers.GRAPH_WRITE_REQUIRES_CONVERGE == "graph_write_requires_converge"
    assert f"`{handlers.GRAPH_WRITE_REQUIRES_CONVERGE}`" in _section()


def _reason(contract: object) -> str | None:
    router = MagicMock()
    router.graph_sync_contract.return_value = contract
    with patch("app.engines.packet_router.get_router", return_value=router):
        return handlers._enrich_graph_skip_reason("t", "e-1", "Facility", MagicMock())


def test_plasticos_0_6_3_facility_is_two_writer_so_enrich_skips() -> None:
    spec = DomainYamlReader(REPO / "domains").load("plasticos").raw_spec
    contract = resolve_graph_sync_contract(spec, node_label="Facility")
    assert contract is not None and "line_provenance" in (contract.row_schema or {})
    assert _reason(contract) == handlers.GRAPH_WRITE_REQUIRES_CONVERGE


def test_a_legacy_or_unresolved_endpoint_runs_the_leg() -> None:
    assert _reason(resolve_graph_sync_contract(DEPOT_SPEC, node_label="Depot")) is None
    assert _reason(None) is None
