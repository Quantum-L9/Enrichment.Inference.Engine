"""
tests/contracts/test_observed_association_ingest_contract.py

The contract doc docs/contracts/observed-association-ingest.md, the golden
fixtures and the handler agree: the result keys and the status -> outcome table
are the same in all three, the request fixture is the doc's contract, and the
handler's answer to the golden request has the golden result's shape.
Synthetic fixtures only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.engines import observed_association_ingest as ingest
from app.services.crm.odoo_ingress import REQUEST_CONTRACT
from tests.unit.test_observed_association_ingest_handler import (
    call,
    env,  # noqa: F401  (fixture)
    golden_request,
    router,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
DOC = REPO / "docs/contracts/observed-association-ingest.md"
FIXTURES = REPO / "tests/fixtures/observed_association_ingest"
RESULT = FIXTURES / "observed-association-ingest.v1.result.example.json"


def _doc() -> str:
    return DOC.read_text(encoding="utf-8")


def _golden_result() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(RESULT.read_text(encoding="utf-8"))
    return loaded


def test_the_doc_names_the_action_the_handler_and_both_contracts() -> None:
    doc = _doc()
    assert f"`{ingest.ACTION}`" in doc
    assert "handle_observed_association_ingest" in doc
    assert REQUEST_CONTRACT in doc and ingest.RESULT_CONTRACT in doc
    assert golden_request()["contract"] == REQUEST_CONTRACT
    assert _golden_result()["contract"] == ingest.RESULT_CONTRACT


def test_the_doc_status_table_is_the_handlers() -> None:
    rows = re.findall(r"^\| `(synced|refused|retryable)` \| `([A-Z_]+)`", _doc(), re.MULTILINE)
    documented = {status: outcome for outcome, status in rows}
    expected = {**ingest._OUTCOME_BY_STATUS, ingest.SYNCED: ingest.SYNCED_OUTCOME}
    assert documented == expected


def test_the_doc_lists_exactly_the_golden_result_keys() -> None:
    keys_line = next(line for line in _doc().splitlines() if line.startswith("Keys: "))
    documented = re.findall(r"`([a-z_]+)`", keys_line)
    assert documented == list(_golden_result())


def test_the_doc_records_meaning_lifecycle_and_unchanged_pull_paths() -> None:
    doc = _doc()
    assert "association membership only" in doc
    assert "No withdrawal path exists in v1" in doc and "OD-16" in doc
    assert "HubSpot and Salesforce pull" in doc and "unchanged" in doc
    for env_name in (
        "L9_OBSERVED_ASSOCIATION_INGEST_ENABLED",
        "L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON",
        "OBSERVED_ASSOCIATION_SEND_ENABLED",
    ):
        assert env_name in doc


async def test_the_handler_answers_the_golden_request_in_the_golden_shape(
    router: Any,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    result, _spy = await call(router, env, golden_request())
    golden = _golden_result()
    assert list(result) == list(golden)
    for key in (
        "contract",
        "outcome",
        "status",
        "source_ref",
        "mapping_verification",
        "created",
        "replayed",
        "detail",
    ):
        assert result[key] == golden[key], key
    assert type(result["evidence_ref"]) is type(golden["evidence_ref"])
    assert re.fullmatch(r"evidence:odoo:association:[0-9a-f]{24}", result["evidence_ref"])
