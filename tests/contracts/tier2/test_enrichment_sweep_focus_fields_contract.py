"""Tier 2: the sweep's `focus_fields` revision (docs/contracts/enrichment-sweep.md section 8).

Revision 1 (2026-12-20, ADR-014) adds one optional candidate member, one skip
reason and one counter, and nothing else. Pinned here, document against code:

1. the member is named in sections 1.1, 3.1 and 8, and the server knows it only
   while `L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED` is true (default false): off,
   its candidate is rejected `invalid_candidate`, the reason an unknown member
   already had;
2. it is a filter: the targets of a candidate with a focus are a subset of the
   targets it would have had without one, in the same order, and a malformed
   focus rejects the candidate instead of being repaired;
3. the reply shapes are unchanged: no new rejection reason, and the one new skip
   reason and the one new counter are the names section 8 gives;
4. every skip reason section 6.2 lists is one the engine writes.

The run itself (skip, counter, replay, storage) is exercised in
tests/unit/test_enrichment_sweep.py and, through the real converge path, in
tests/unit/test_sweep_closed_loop.py.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.config import Settings
from app.engines import enrichment_sweep
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.enrichment_sweep import (
    FOCUS_FIELDS,
    NO_FOCUS_TARGETS,
    TARGETS_DROPPED_UNFOCUSED,
    Readiness,
    focused_targets,
    targets_for,
    validate_request,
)
from app.engines.spec_types import node_properties
from app.services import sweep_store

REPO = Path(__file__).resolve().parents[3]
DOC = REPO / "docs" / "contracts" / "enrichment-sweep.md"
ENV_CONTRACT = REPO / "docs" / "contracts" / "config" / "env-contract.yaml"
SETTING = "L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED"

CARTRIDGES = REPO / "tests" / "fixtures" / "cartridges"
TENANT = sorted(p.name for p in CARTRIDGES.iterdir() if (p / "spec.yaml").exists())[0]
CONFIG = DomainYamlReader(CARTRIDGES).load(TENANT)
NODE = sorted(CONFIG.node_schemas)[0]
DECLARED = [p["name"] for p in node_properties(CONFIG.raw_spec, NODE) or []]


def _section(number: str) -> str:
    """The text of one `## <number>.` (or `### <number>`) section of the contract."""
    text = DOC.read_text()
    match = re.search(rf"^#+ {re.escape(number)}\.? .*$", text, flags=re.MULTILINE)
    assert match is not None, f"section {number} is missing from {DOC.name}"
    level = len(match.group(0)) - len(match.group(0).lstrip("#"))
    rest = text[match.end() :]
    end = re.search(rf"^#{{1,{level}}} ", rest, flags=re.MULTILINE)
    return rest[: end.start()] if end else rest


def _request(candidate: dict[str, Any]) -> dict[str, Any]:
    return {"candidates": [candidate], "daily_budget_usd": 1, "idempotency_key": "k"}


def _candidate(**members: Any) -> dict[str, Any]:
    return {"entity_id": "rec-1", "node_label": NODE, "entity": {}, **members}


# ── 1. The member and its setting ──────────────────────────────────────────


def test_the_contract_names_the_member_where_candidates_are_specified() -> None:
    assert FOCUS_FIELDS == "focus_fields"
    for number in ("1.1", "3.1", "8.1"):
        assert f"`{FOCUS_FIELDS}`" in _section(number), f"section {number}"
    revision = re.search(
        r"^## 8\. Revision 1 \((\d{4}-\d{2}-\d{2}), additive\)$", DOC.read_text(), re.M
    )
    assert revision is not None and revision.group(1) == "2026-12-20"


def test_the_setting_is_documented_and_off_by_default() -> None:
    assert Settings.model_fields["l9_enrichment_sweep_focus_fields_enabled"].default is False
    row = re.search(rf"^\| `{SETTING}` \| `(\w+)` \|", _section("2"), flags=re.MULTILINE)
    assert row is not None and row.group(1) == "false"
    variables = yaml.safe_load(ENV_CONTRACT.read_text())["variables"]
    declared = [v for v in variables if v["name"] == SETTING]
    assert len(declared) == 1 and declared[0]["default"] is False


def test_setting_off_the_member_is_unknown_and_its_candidate_is_rejected() -> None:
    assert FOCUS_FIELDS not in enrichment_sweep._CANDIDATE_KEYS
    request = _request(_candidate(focus_fields=[DECLARED[0]]))
    for default_or_off in (
        validate_request(request, CONFIG, 10),
        validate_request(request, CONFIG, 10, focus_fields_enabled=False),
    ):
        assert default_or_off.accepted == ()
        assert default_or_off.rejected == ({"entity_id": "rec-1", "reason": "invalid_candidate"},)


def test_setting_on_the_member_is_accepted_and_kept_as_received() -> None:
    focus = [DECLARED[1], "a_name_the_cartridge_does_not_declare", DECLARED[0]]
    accepted = validate_request(
        _request(_candidate(focus_fields=focus)), CONFIG, 10, focus_fields_enabled=True
    ).accepted
    assert [c[FOCUS_FIELDS] for c in accepted] == [focus]
    without = validate_request(_request(_candidate()), CONFIG, 10, focus_fields_enabled=True)
    assert FOCUS_FIELDS not in without.accepted[0]
    assert without == validate_request(_request(_candidate()), CONFIG, 10)


# ── 2. A filter, fail-closed ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "focus",
    [None, "name", {"name": 1}, [], [1], [""], [" "], ["a", "a"], ["a", None]],
    ids=["null", "string", "object", "empty", "number", "empty-name", "blank", "repeat", "mixed"],
)
def test_a_malformed_focus_is_invalid_candidate_never_repaired(focus: object) -> None:
    result = validate_request(
        _request(_candidate(focus_fields=focus)), CONFIG, 10, focus_fields_enabled=True
    )
    assert result.accepted == ()
    assert result.rejected == ({"entity_id": "rec-1", "reason": "invalid_candidate"},)


@pytest.mark.parametrize(
    "focus",
    [
        [DECLARED[0]],
        [DECLARED[2], DECLARED[0]],
        ["undeclared_but_named_by_readiness"],
        [DECLARED[3]],
        [*DECLARED, "undeclared_but_named_by_readiness", "named_by_nobody"],
    ],
    ids=["one", "reordered", "undeclared", "not-named-by-readiness", "everything"],
)
def test_focused_targets_are_a_subset_of_the_unfocused_targets_in_their_order(
    focus: list[str],
) -> None:
    readiness = Readiness(
        entity_id="rec-1",
        critical_gaps=(DECLARED[0], "undeclared_but_named_by_readiness"),
        enrichment_targets=(DECLARED[1], DECLARED[2], DECLARED[0]),
        readiness_score=0.4,
        grade=None,
        gate_completeness=None,
        batch=0,
        position=0,
    )
    unfocused, _ = targets_for(readiness, set(DECLARED))
    kept, dropped = focused_targets(unfocused, focus)
    assert set(kept) <= set(unfocused), "a focus never adds a target"
    assert kept == [name for name in unfocused if name in focus]
    assert sorted(kept + dropped) == sorted(unfocused)


# ── 3. Reply shapes ────────────────────────────────────────────────────────


def test_the_revision_adds_no_rejection_reason() -> None:
    listed = re.search(r"Rejection reasons: ([^.]+)\.", _section("3.3"))
    assert listed is not None
    reasons = set(re.findall(r"`([a-z_]+)`", listed.group(1)))
    assert "invalid_candidate" in reasons
    assert not {r for r in reasons if "focus" in r}


def test_the_new_skip_reason_and_counter_are_the_names_section_8_gives() -> None:
    assert NO_FOCUS_TARGETS == "no_focus_targets"
    assert TARGETS_DROPPED_UNFOCUSED == "targets_dropped_unfocused"
    seen = _section("8.2")
    assert f"`{NO_FOCUS_TARGETS}`" in seen and f"`{TARGETS_DROPPED_UNFOCUSED}`" in seen
    # Neither is a counter a sweep carries from the start: a consumer that never
    # sends a focus never sees them.
    assert set(enrichment_sweep._Run().stats) == {"enriched", "targets_dropped_undeclared"}


# ── 4. The skip reasons section 6.2 lists ──────────────────────────────────

# Every reason a sweep's `skipped` can carry, sections 3.4, 4, 5 and 8.
SKIP_REASONS = {
    "readiness_disabled",
    "readiness_refused",
    "readiness_failed",
    "readiness_malformed",
    "readiness_absent",
    "cartridge_unavailable",
    "no_readiness_gaps",
    "no_declared_targets",
    NO_FOCUS_TARGETS,
    "budget_exhausted",
    "budget_ledger_unavailable",
    "converge_failed",
    sweep_store.SWEEP_FAILED,
}


def _string_constants(module: Any) -> set[str]:
    tree = ast.parse(Path(module.__file__).read_text())
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_section_6_2_lists_the_skip_reasons_and_the_engine_writes_each() -> None:
    bullet = re.search(
        r"`skipped\[\]\.reason` is one of:(.+?)(?:\n\n|\n\* |\n#)", _section("6.2"), re.S
    )
    assert bullet is not None
    listed = set(re.findall(r"`([a-z_]+)`", bullet.group(1))) - {FOCUS_FIELDS}
    assert listed == SKIP_REASONS
    written = _string_constants(enrichment_sweep) | _string_constants(sweep_store)
    assert listed <= written, f"listed but never written: {sorted(listed - written)}"
