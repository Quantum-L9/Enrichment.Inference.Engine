"""`l9-ops` consumer path: qualification across publications, and unlock parity.

Mission L9-DOMAIN-OPERATIONALIZATION-01, increment 2 (consumer qualification).
The merged 0.4.0 baseline proved one publication through converge. This file
qualifies the path a real consumer depends on, using only existing machinery:

1. **Supersession across publications.** Two lowered publications of one
   repository (later `published_at`) carried as two observations of one field
   in one request: the strictly later value is the premise, the earlier is
   `superseded`, and derivations read the later value with lineage to it.
2. **Contradiction.** Equal-time disagreeing observations stay `conflicting`:
   no premise, no derivation, the field admitted nowhere. Surfacing is the
   existing `field_evidence` entry (`state`, `conflict.candidates`).
3. **Withdrawal.** A manifest recording withdrawals is refused whole by the
   producer; the graph-association withdrawal lane (N21) stays untouched.
4. **Unlock parity.** The producer receipt's unlock credit equals EIE's
   canonical `_condition_unlock_values` on every committed request, and the
   receipt ranks by that credit.

Offline: no network, no provider. The provider seam counts calls.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from app.core.config import get_settings
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.inference.rule_engine import infer
from app.engines.inference.rule_loader import parse_rules
from app.engines.inference_bridge_adapter import _condition_unlock_values
from app.models.schemas import EnrichResponse
from tools import l9_ops_observation_requests as producer

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
SLICE = REPO / "tests/fixtures/l9_ops_topology"
SPEC_PATH = CARTRIDGES / "l9-ops" / "spec.yaml"
FLAG = "l9_observation_premises_enabled"
DOMAIN_ID = "l9-ops"
EARLY = "2026-11-02T03:04:05Z"
LATE = "2026-12-26T00:58:23Z"


def _spec() -> dict[str, Any]:
    loaded = yaml.safe_load(SPEC_PATH.read_bytes())
    assert isinstance(loaded, dict)
    return loaded


def _registry() -> Any:
    return parse_rules(_spec()["inference_rules"], strict=True)


def _real_requests() -> list[dict[str, Any]]:
    text = (SLICE / producer.REQUESTS_FILE).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


REAL = _real_requests()


def _observation(field: str, value: Any, observed_at: str, ref: str) -> dict[str, Any]:
    return {
        "field": field,
        "value": value,
        "source_kind": producer.SOURCE_KIND,
        "source_ref": ref,
        "observed_at": observed_at,
        "confidence": 0.9,
    }


def _base_request(observations: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "contract": producer.CONTRACT,
        "cartridge": {"id": DOMAIN_ID, "version": producer.CARTRIDGE_VERSION},
        "node": producer.NODE,
        "targets": [{"field": name} for name in producer.TARGETS],
        "observations": observations,
        "entity": {
            "id": "repo:synthetic/consumer-path",
            "repository_id": "repo:synthetic/consumer-path",
        },
        "object_type": "repository",
        "objective": producer.OBJECTIVE,
        "max_passes": 1,
    }


class ProviderSeam:
    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, *_args: Any, **_kwargs: Any) -> EnrichResponse:
        self.calls += 1
        return EnrichResponse(state="completed", fields={}, confidence=0.0, tokens_used=0)


async def _converge(payload: dict[str, Any]) -> tuple[dict[str, Any], ProviderSeam]:
    from app.engines import handlers
    from app.services.side_effect_coordinator import get_side_effect_coordinator

    seam = ProviderSeam()
    with (
        patch("app.engines.handlers._domain_reader", DomainYamlReader(CARTRIDGES)),
        patch(
            "app.engines.enrichment_orchestrator.enrich_entity",
            AsyncMock(side_effect=seam.reply),
        ),
        patch("app.services.result_store.ResultStore.persist_enrich_response"),
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        router_factory.return_value.notify_graph_sync = AsyncMock()
        router_factory.return_value.notify_score_invalidate = AsyncMock()
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock()
        get_side_effect_coordinator().reset_for_tests()
        try:
            result = await handlers.handle_converge(DOMAIN_ID, copy.deepcopy(payload))
        finally:
            get_side_effect_coordinator().reset_for_tests()
    return result, seam


# ── Supersession: a later publication's value is the premise ─────────────────


async def test_a_strictly_later_publication_supersedes_the_earlier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), FLAG, True)
    request = _base_request(
        [
            _observation("provided_capability_count", 1, EARLY, "early-count"),
            _observation("provided_capability_count", 3, LATE, "late-count"),
            _observation("repository_dependent_count", 2, LATE, "late-dependents"),
            _observation("repository_dependency_count", 1, LATE, "late-dependencies"),
        ]
    )
    result, seam = await _converge(request)
    assert seam.calls == 0
    evidence = result["field_evidence"]

    count = evidence["provided_capability_count"]
    assert count["state"] == "observed"
    assert count["value"] == 3
    assert count["sources"][0]["source_ref"] == "late-count"
    assert count["superseded"]["basis"] == "observed_at"
    (superseded,) = count["superseded"]["candidates"]
    assert superseded["value"] == 1
    assert superseded["sources"][0]["source_ref"] == "early-count"

    # Derivations read the current value only, lineage naming its source.
    provides = evidence["provides_capabilities"]
    assert (provides["state"], provides["value"]) == ("inferred", True)
    assert provides["derivation"]["input_sources"] == {"provided_capability_count": ["late-count"]}
    assert evidence["is_dependency_integration_point"]["state"] == "inferred"
    assert result["fields"]["provides_capabilities"] is True


# ── Contradiction: equal-time disagreement withholds every derivation ────────


async def test_equal_time_disagreement_stays_conflicting_and_derives_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), FLAG, True)
    request = _base_request(
        [
            _observation("provided_capability_count", 1, EARLY, "count-a"),
            _observation("provided_capability_count", 2, EARLY, "count-b"),
            _observation("provided_capability_kinds", ["command"], EARLY, "kinds"),
        ]
    )
    result, seam = await _converge(request)
    assert seam.calls == 0
    evidence = result["field_evidence"]

    count = evidence["provided_capability_count"]
    assert count["state"] == "conflicting"
    assert count["admitted"] is False
    assert count["confidence"] is None
    assert {c["value"] for c in count["conflict"]["candidates"]} == {1, 2}
    assert count["conflict"]["resolution"] is None

    # No premise was taken from the disputed field, so nothing derives from it;
    # the undisputed kinds premise still derives on its own.
    assert evidence["provides_capabilities"]["state"] == "unknown"
    assert "provides_capabilities" not in result["fields"]
    assert evidence["provides_command_capability"]["state"] == "inferred"


# ── Withdrawal: the producer refuses a manifest that emits any ───────────────


def test_a_manifest_withdrawal_refuses_the_run(tmp_path: Path) -> None:
    from tests.unit.test_l9_ops_observation_requests import _synthetic, _write

    files = _synthetic()
    files["manifest.jsonl"][0]["withdrawals_emitted"] = 1
    directory = _write(tmp_path, files)
    with pytest.raises(producer.EvidenceError, match="withdrawals"):
        producer.load_evidence(directory)


# ── Unlock parity: receipt credit == canonical converge-time credit ──────────


@pytest.mark.parametrize("request_body", REAL, ids=[r["entity"]["repository_id"] for r in REAL])
def test_producer_unlock_credit_matches_the_canonical_engine(request_body: dict[str, Any]) -> None:
    stated = {o["field"]: o["value"] for o in request_body["observations"]}
    known = {**stated, **infer(stated, _registry()).derived_fields}
    canonical = _condition_unlock_values(_registry(), known)
    producer_credit = {
        field: credit
        for field, (credit, _outputs) in producer._premise_unlocks(set(stated)).items()
    }
    assert producer_credit == canonical


def test_the_receipt_ranks_by_canonical_credit_not_field_count() -> None:
    receipt = (SLICE / producer.RECEIPT_FILE).read_text(encoding="utf-8")
    # `provided_capability_kinds` solely blocks six rules (three per-kind, three
    # pair rules) while unlocking four distinct fields: the receipt must rank
    # and state the canonical credit, not the distinct-field count.
    assert "(unlock credit 6)" in receipt
    assert "would unlock" in receipt
    lines = [
        line for line in receipt.splitlines() if "provided_capability_kinds` would unlock" in line
    ]
    assert lines and all("(unlock credit 6)" in line for line in lines)
