"""Unit contract of observation premises (L9_OBSERVATION_PREMISES_ENABLED, OD-4).

The qualification step alone, with synthetic observations: admissibility by a
property's own `evidence_classes`, one agreeing value, supersession by
`observed_at`, and contradiction. Then the evidence builders the flag turns on,
and the native-spec check of `evidence_classes`. Nothing here names a real
cartridge, repository or source kind.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines.convergence.field_evidence import build_field_evidence
from app.engines.convergence.observation_evidence import (
    inadmissible_sources,
    observation_evidence,
    qualified_observation_evidence,
)
from app.engines.convergence.observation_premises import (
    CONFLICTING,
    INADMISSIBLE,
    OBSERVED,
    SUPERSEDED,
    evidence_classes,
    qualify,
)
from app.engines.domain_spec_schema import validate_spec

pytestmark = pytest.mark.unit

IDENTITY = {"subject_ref": "subject:1", "subject_type": None, "role": None}
T1, T2, T3 = (
    "2026-01-01T00:00:00+00:00",
    "2026-02-01T00:00:00+00:00",
    "2026-03-01T00:00:00+00:00",
)


def _obs(value: Any, ref: str, kind: str = "kind.a", field: str = "f", **extra: Any) -> dict:
    return {"field": field, "value": value, "source_kind": kind, "source_ref": ref, **extra}


# ── Admissibility ────────────────────────────────────────────────────────────


def test_no_declared_classes_admits_every_kind() -> None:
    assert evidence_classes({"f": ({"name": "f", "type": "string"},)}, "f") is None
    assert evidence_classes(None, "f") is None


def test_declared_classes_restrict_the_field() -> None:
    declarations = {"f": ({"name": "f", "type": "string", "evidence_classes": ["kind.a"]},)}
    q = qualify([_obs("v", "r1", "kind.a"), _obs("v", "r2", "kind.b")], declarations)
    entry = q.fields["f"]
    assert entry.state == OBSERVED
    assert entry.source_refs == ["r1"]
    assert [o["source_ref"] for o in entry.inadmissible] == ["r2"]
    assert q.premises() == {"f": "v"}
    assert [o["source_ref"] for o in q.admissible] == ["r1"]


def test_only_inadmissible_observations_are_no_premise() -> None:
    declarations = {"f": ({"name": "f", "type": "string", "evidence_classes": ["kind.a"]},)}
    q = qualify([_obs("v", "r1", "kind.b")], declarations)
    assert q.fields["f"].state == INADMISSIBLE
    assert q.premises() == {}
    assert q.admissible == ()


# ── One value, supersession, contradiction ───────────────────────────────────


def test_agreeing_observations_are_one_premise_with_every_ref() -> None:
    q = qualify([_obs("v", "r1"), _obs("v", "r2")], None)
    assert q.fields["f"].state == OBSERVED
    assert q.premise_sources() == {"f": ["r1", "r2"]}
    assert q.stated_confidence() == {}  # nothing stated, nothing assigned


def test_stated_confidence_is_kept_only_when_single() -> None:
    assert qualify([_obs("v", "r1", confidence=0.6)], None).stated_confidence() == {"f": 0.6}
    two = qualify([_obs("v", "r1", confidence=0.6), _obs("v", "r2", confidence=0.7)], None)
    assert two.stated_confidence() == {}


def test_a_strictly_later_value_supersedes_the_earlier() -> None:
    q = qualify([_obs("old", "r1", observed_at=T1), _obs("new", "r2", observed_at=T2)], None)
    entry = q.fields["f"]
    assert entry.state == SUPERSEDED
    assert entry.value == "new"
    assert [[o["source_ref"] for o in g] for g in entry.superseded] == [["r1"]]
    assert q.premises() == {"f": "new"}


@pytest.mark.parametrize(
    "observations",
    [
        # same instant: a simultaneous contradiction (A6b)
        [_obs("a", "r1", observed_at=T1), _obs("b", "r2", observed_at=T1)],
        # a time missing: no temporal evidence to tell them apart
        [_obs("a", "r1", observed_at=T1), _obs("b", "r2")],
        # interleaved: neither value precedes the other
        [
            _obs("a", "r1", observed_at=T1),
            _obs("b", "r2", observed_at=T2),
            _obs("a", "r3", observed_at=T3),
        ],
    ],
    ids=["same-instant", "time-missing", "interleaved"],
)
def test_anything_else_stays_conflicting_and_is_no_premise(observations: list[dict]) -> None:
    q = qualify(observations, None)
    assert q.fields["f"].state == CONFLICTING
    assert q.premises() == {}


# ── Evidence the flag turns on ───────────────────────────────────────────────


def test_qualified_evidence_equals_plain_evidence_without_supersession() -> None:
    observations = [_obs("v", "r1"), _obs("v", "r2"), _obs(1, "r3", field="g")]
    q = qualify(observations, None)
    assert qualified_observation_evidence(q, IDENTITY) == observation_evidence(
        observations, IDENTITY
    )


def test_superseded_value_is_observed_never_conflicting() -> None:
    q = qualify([_obs("old", "r1", observed_at=T1), _obs("new", "r2", observed_at=T2)], None)
    entry = qualified_observation_evidence(q, IDENTITY)["f"]
    assert entry["state"] == "observed"
    assert entry["value"] == "new"
    assert entry["conflict"] is None
    assert [s["source_ref"] for s in entry["sources"]] == ["r2"]
    (older,) = entry["superseded"]["candidates"]
    assert older["value"] == "old"
    assert [s["source_ref"] for s in older["sources"]] == ["r1"]
    assert entry["superseded"]["basis"] == "observed_at"


def test_inadmissible_sources_are_stated_not_counted() -> None:
    (source,) = inadmissible_sources([_obs("v", "r9", "kind.b")])
    assert source["admissible"] is False
    assert source["source_ref"] == "r9"
    assert source["method"] == "kind.b"


def test_derivation_input_sources_only_when_provenance_records_them() -> None:
    produced = {"d": {"value": "x", "confidence": 0.9, "source": "inference", "pass_number": 1}}
    base = {"rule_id": "r", "rule_version": "1", "inputs": {"f": "v"}}
    kwargs: dict[str, Any] = {
        "requested": ["d"],
        "fields": {"d": "x"},
        "produced": produced,
        "withheld": {},
        "entity": {},
        "identity": IDENTITY,
        "unknown_reason": "no_evidence",
    }
    plain = build_field_evidence(provenance={"d": base}, **kwargs)["d"]["derivation"]
    assert "input_sources" not in plain  # flag off: byte-identical
    lined = build_field_evidence(
        provenance={"d": {**base, "input_sources": {"f": ["r1", "r2"]}}}, **kwargs
    )["d"]["derivation"]
    assert lined["input_sources"] == {"f": ["r1", "r2"]}
    assert {k: v for k, v in lined.items() if k != "input_sources"} == plain


# ── Native spec: evidence_classes ────────────────────────────────────────────


def _spec(prop: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": "t-spec",
        "version": "0.1.0",
        "ontology": {"nodes": [{"label": "N", "properties": [prop]}]},
    }


def test_spec_accepts_a_distinct_nonempty_class_list() -> None:
    spec = _spec({"name": "f", "type": "string", "evidence_classes": ["kind.a", "kind.b"]})
    assert validate_spec(spec, "t-spec") == spec


@pytest.mark.parametrize("classes", [[], "kind.a", ["kind.a", "kind.a"], [""], [1]])
def test_spec_refuses_a_malformed_class_list(classes: Any) -> None:
    with pytest.raises(ValueError, match="evidence_classes"):
        validate_spec(_spec({"name": "f", "type": "string", "evidence_classes": classes}), "t-spec")


# ── Units: a premise is read on the property's own scale ─────────────────────

PERCENT = {"f": ({"name": "f", "type": "float", "unit": "percent"},)}


@pytest.mark.parametrize(
    ("unit", "is_premise"),
    [("percent", True), ("fraction", False), (None, False)],
    ids=["same-unit", "other-unit", "unit-unstated"],
)
def test_a_premise_must_state_the_declared_unit(unit: str | None, is_premise: bool) -> None:
    extra = {} if unit is None else {"unit": unit}
    q = qualify([_obs(0.05, "r1", **extra)], PERCENT)
    assert q.fields["f"].state == OBSERVED  # still evidence either way
    assert (q.premises() == {"f": 0.05}) is is_premise
    assert (q.unit_mismatches() == ["f"]) is not is_premise


def test_no_declared_unit_takes_only_unitless_observations() -> None:
    assert qualify([_obs(5, "r1")], None).premises() == {"f": 5}
    assert qualify([_obs(5, "r1", unit="x")], None).premises() == {}


# ── A5 lineage: a stated premise is never re-read as an unstated derivation ──


@pytest.mark.parametrize(
    ("premise_x", "derived_y"),
    [("a_x", "z_y"), ("z_x", "a_y")],
    ids=["x-sorts-first", "y-sorts-first"],
)
def test_a_stated_premise_stays_stated_whatever_the_name_order(
    premise_x: str, derived_y: str
) -> None:
    """X is a stated premise and also derived from an unstated premise P in this run.

    Rule Y reads X. The premise branch is exclusive, so Y rests on X's stated
    confidence: `stated_premises`, whichever of X and Y sorts first.
    """
    from types import SimpleNamespace

    from app.engines.convergence.confidence_tracker import ConfidenceTracker
    from app.engines.convergence_controller import _record_input_sources

    q = qualify(
        [
            _obs("v", "rp", field="p"),  # unstated
            _obs("x", "rx", field=premise_x, confidence=0.7),  # stated
        ],
        None,
    )
    provenance = {
        premise_x: {"rule_id": "rx-rule", "inputs": {"p": "v"}, "cascade_level": 0},
        derived_y: {"rule_id": "ry-rule", "inputs": {premise_x: "x"}, "cascade_level": 0},
    }
    result = SimpleNamespace(provenance=provenance, confidence_map={})
    _record_input_sources(
        result,
        {"p": "v", premise_x: "x"},
        q,
        {},
        ConfidenceTracker(confidence_threshold=0.7),
    )
    assert provenance[derived_y]["confidence_basis"] == "stated_premises"
    assert provenance[derived_y]["input_sources"] == {premise_x: ["rx"]}
    assert premise_x not in (provenance[derived_y].get("input_confidence") or {})
    assert provenance[premise_x]["confidence_basis"] == "unstated_premise"
