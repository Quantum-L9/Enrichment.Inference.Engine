"""E5 measurement: the E3 and E4 measurements rerun with L9_OBSERVATION_PREMISES_ENABLED on.

Campaign eie-domain-neutral-dogfood, lane E5-REPAIR (OD-4 approved). The flag-off
baselines stay where they are (tests/unit/test_l9_dogfood_e3_measure.py on main,
and the E4 measurement on #557). This file runs the same real path in-process,
`handle_converge` -> `run_convergence_loop` -> `_as_response_v2`, with the flag on.

Each test asserts what EIE does now. Where EIE still derives nothing, the test
says so: the l9-org-eie cartridge declares no rule, so the inference column on
the frozen run stays empty. No cartridge is tuned to make a rule fire. No Q-E1
or Q-E2 answer is stated or encoded: frozen values are only carried through and
compared with themselves.

Only the provider seam, persistence, Gate and event sinks are stubbed: no network
and no spend. The provider seam counts calls; with the flag on an
observation-bearing request must make none.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from app.core.config import get_settings
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichResponse

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
FREIGHT, L9 = "freight-carriers", "l9-org-eie"
CONTRACT = "eie.converge.request/v2"
FLAG = "l9_observation_premises_enabled"

REF_A = "repo-a@" + "a" * 40 + ":contracts/peer.yaml#L3-L4;sha256=" + "1" * 64
REF_B = "repo-a@" + "a" * 40 + ":src/client.py#L10-L10;sha256=" + "2" * 64
OLDER, LATER = "2026-10-01T00:00:00+00:00", "2026-11-01T00:00:00+00:00"


@pytest.fixture
def flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), FLAG, True)


@pytest.fixture
def flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), FLAG, False)


def test_the_flag_is_off_by_default() -> None:
    from app.core.config import Settings

    assert Settings.model_fields[FLAG].default is False


# ── Harness ──────────────────────────────────────────────────────────────────


class ProviderSeam:
    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, *_args: Any, **_kwargs: Any) -> EnrichResponse:
        self.calls += 1
        return EnrichResponse(state="completed", fields={}, confidence=0.0, tokens_used=0)


async def _converge(
    root: Path, cartridge: str, payload: dict[str, Any]
) -> tuple[dict[str, Any], ProviderSeam]:
    from app.engines import handlers
    from app.services.side_effect_coordinator import get_side_effect_coordinator

    seam = ProviderSeam()
    with (
        patch("app.engines.handlers._domain_reader", DomainYamlReader(root)),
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
            result = await handlers.handle_converge(cartridge, payload)
        finally:
            get_side_effect_coordinator().reset_for_tests()
    return result, seam


def _obs(field: str, value: Any, ref: str, kind: str, **extra: Any) -> dict[str, Any]:
    return {"field": field, "value": value, "source_kind": kind, "source_ref": ref, **extra}


def _freight(
    targets: list[str], observations: list[dict[str, Any]], entity: dict[str, Any] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "contract": CONTRACT,
        "cartridge": {"id": FREIGHT, "version": "0.1.0"},
        "node": "Carrier",
        "targets": [{"field": name} for name in targets],
        "entity": {"id": "carrier:e5", "legal_name": "Synthetic Carrier", **(entity or {})},
        "object_type": "carrier",
        "objective": "Measure observation premises",
        "max_passes": 1,
    }
    if observations:
        body["observations"] = observations
    return body


def _walk(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def _stable(result: dict[str, Any]) -> dict[str, Any]:
    """The parts of an answer that do not depend on wall-clock time."""
    return {k: result.get(k) for k in ("state", "fields", "field_evidence", "proposals")}


# ── Flag on, no observation: byte-identical to flag off ──────────────────────


async def test_flag_on_without_observations_is_identical_to_flag_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _freight(["fleet_class"], [], entity={"power_units": 820})
    monkeypatch.setattr(get_settings(), FLAG, False)
    off, off_seam = await _converge(CARTRIDGES, FREIGHT, payload)
    monkeypatch.setattr(get_settings(), FLAG, True)
    on, on_seam = await _converge(CARTRIDGES, FREIGHT, payload)
    assert _stable(on) == _stable(off)
    assert on_seam.calls == off_seam.calls == 1


# ── E3 Q2 rerun: an observation is a rule premise ────────────────────────────


async def test_q2_an_observation_premise_fires_the_rule(flag_on: None) -> None:
    """Flag off, this rule stayed silent (E3 Q2). Flag on, the observation is its premise."""
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a")]
    result, seam = await _converge(CARTRIDGES, FREIGHT, _freight(["fleet_class"], observations))

    derived = result["field_evidence"]["fleet_class"]
    assert derived["state"] == "inferred"
    assert derived["value"] == "enterprise"
    # The premise itself stays evidence: observed, never admitted.
    premise = result["field_evidence"]["power_units"]
    assert premise["state"] == "observed"
    assert premise["admitted"] is False
    assert "power_units" not in result["fields"]
    # Repair 5: an observation-bearing request asks no provider (A4: $0).
    assert seam.calls == 0
    assert result["convergence_reason"] == "observation_premises_only"


async def test_q3_derivation_names_rule_version_and_every_premise_ref(flag_on: None) -> None:
    """A8: rule id, rule version and the premise's source_refs, on the derived entry."""
    observations = [
        _obs("power_units", 820, REF_A, "fixture.kind.a"),
        _obs("power_units", 820, REF_B, "fixture.kind.b"),
    ]
    result, _seam = await _converge(CARTRIDGES, FREIGHT, _freight(["fleet_class"], observations))

    derivation = result["field_evidence"]["fleet_class"]["derivation"]
    assert derivation["method"] == "fleet-class-enterprise"
    assert derivation["rule_or_model_version"] == "freight-carriers-inference-0.1.0"
    assert derivation["inputs"] == ["power_units"]
    assert derivation["input_sources"] == {"power_units": [REF_A, REF_B]}
    record = _record(result, "fleet_class")
    # A5: an unstated premise confidence is null in the lineage and in the
    # arithmetic, never 1.0: the derived confidence is null, not the rule's.
    assert record["input_confidence"] == {"power_units": None}
    assert record["confidence"] is None
    assert record["confidence_basis"] == "unstated_premise"
    assert result["field_evidence"]["fleet_class"]["confidence"] is None
    assert derivation["confidence_basis"] == "unstated_premise"


def _record(result: dict[str, Any], name: str) -> dict[str, Any]:
    return next(
        e["inference_provenance"][name]
        for e in result["inferences"]
        if name in e.get("inference_provenance", {})
    )


async def test_a5_stated_premises_bound_the_derived_confidence(flag_on: None) -> None:
    """All premises state a confidence: min(rule, premises), basis stated_premises."""
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a", confidence=0.6)]
    result, _seam = await _converge(CARTRIDGES, FREIGHT, _freight(["fleet_class"], observations))

    record = _record(result, "fleet_class")
    assert record["input_confidence"] == {"power_units": 0.6}
    assert record["confidence"] == min(record["rule_confidence"], 0.6) == 0.6
    assert record["confidence_basis"] == "stated_premises"
    entry = result["field_evidence"]["fleet_class"]
    assert entry["confidence"] == 0.6
    assert entry["derivation"]["confidence_basis"] == "stated_premises"


async def test_a5_an_unstated_premise_stays_null_through_a_cascade(flag_on: None) -> None:
    """A value derived from a derivation over an unstated premise is null too."""
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a")]
    result, _seam = await _converge(
        CARTRIDGES,
        FREIGHT,
        _freight(["service_tier"], observations, entity={"on_time_pct": 0.97}),
    )
    entry = result["field_evidence"]["service_tier"]
    assert entry["state"] == "inferred"
    assert entry["value"] == "preferred"
    assert entry["confidence"] is None
    assert entry["derivation"]["confidence_basis"] == "unstated_premise"
    assert entry["derivation"]["input_sources"]["fleet_class"] == ["rule:fleet-class-enterprise"]


async def test_a5_derivations_without_premises_keep_their_confidence(flag_on: None) -> None:
    """Flag on, a request with observations: a body-only derivation is unchanged."""
    observations = [_obs("hazmat_endorsed", True, REF_A, "fixture.kind.a", confidence=0.9)]
    result, _seam = await _converge(
        CARTRIDGES,
        FREIGHT,
        _freight(["haul_profile"], observations, entity={"avg_haul_miles": 612.0}),
    )
    record = _record(result, "haul_profile")
    assert "confidence_basis" not in record
    assert record["confidence"] == record["rule_confidence"]
    assert "confidence_basis" not in result["field_evidence"]["haul_profile"]["derivation"]


async def test_q3_body_and_observation_inputs_are_told_apart(flag_on: None) -> None:
    """A body fact outranks an observation; its lineage says it came from the entity."""
    observations = [_obs("hazmat_endorsed", True, REF_A, "fixture.kind.a")]
    result, _seam = await _converge(
        CARTRIDGES,
        FREIGHT,
        _freight(["hazmat_qualified"], observations, entity={"safety_rating": "satisfactory"}),
    )
    derivation = result["field_evidence"]["hazmat_qualified"]["derivation"]
    assert derivation["input_sources"] == {
        "hazmat_endorsed": [REF_A],
        "safety_rating": ["entity.safety_rating"],
    }


# ── E3 Q4 rerun: stale vs simultaneous contradiction ─────────────────────────


async def test_q4_stale_is_superseded_and_simultaneous_stays_conflicting(flag_on: None) -> None:
    stale = [
        _obs("power_units", 40, REF_A, "fixture.kind.a", observed_at=OLDER),
        _obs("power_units", 820, REF_B, "fixture.kind.a", observed_at=LATER),
    ]
    simultaneous = [
        _obs("power_units", 40, REF_A, "fixture.kind.a", observed_at=LATER),
        _obs("power_units", 820, REF_B, "fixture.kind.a", observed_at=LATER),
    ]
    stale_result, _s = await _converge(CARTRIDGES, FREIGHT, _freight(["fleet_class"], stale))
    simul_result, _s = await _converge(CARTRIDGES, FREIGHT, _freight(["fleet_class"], simultaneous))

    # A6: the earlier statement is superseded, never a contradiction.
    entry = stale_result["field_evidence"]["power_units"]
    assert entry["state"] == "observed"
    assert entry["value"] == 820
    assert entry["conflict"] is None
    assert [c["value"] for c in entry["superseded"]["candidates"]] == [40]
    assert stale_result["field_evidence"]["fleet_class"]["value"] == "enterprise"
    # A6b: a simultaneous contradiction stays conflicting, unresolved, no premise.
    entry = simul_result["field_evidence"]["power_units"]
    assert entry["state"] == "conflicting"
    assert entry["conflict"]["resolution"] is None
    assert "superseded" not in entry
    assert simul_result["field_evidence"]["fleet_class"]["state"] == "unknown"


# ── Admissibility by the cartridge's own evidence_classes ────────────────────


@pytest.fixture
def classed_root(tmp_path: Path) -> Path:
    """freight-carriers with one property restricted to one synthetic class."""
    spec = yaml.safe_load((CARTRIDGES / FREIGHT / "spec.yaml").read_bytes())
    for node in spec["ontology"]["nodes"]:
        for prop in node["properties"]:
            if prop["name"] == "power_units":
                prop["evidence_classes"] = ["fixture.kind.a"]
    (tmp_path / FREIGHT).mkdir()
    (tmp_path / FREIGHT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return tmp_path


async def test_an_inadmissible_observation_is_stated_never_a_premise(
    flag_on: None, classed_root: Path
) -> None:
    observations = [_obs("power_units", 820, REF_B, "fixture.kind.b")]
    result, seam = await _converge(classed_root, FREIGHT, _freight(["fleet_class"], observations))

    entry = result["field_evidence"]["power_units"]
    assert entry["state"] == "unknown"
    assert entry["unknown_reason"] == "no_admissible_evidence"
    (refused,) = entry["inadmissible_sources"]
    assert (refused["source_ref"], refused["method"], refused["admissible"]) == (
        REF_B,
        "fixture.kind.b",
        False,
    )
    assert result["field_evidence"]["fleet_class"]["state"] == "unknown"
    assert seam.calls == 0


async def test_an_admissible_class_is_a_premise(flag_on: None, classed_root: Path) -> None:
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a")]
    result, _seam = await _converge(classed_root, FREIGHT, _freight(["fleet_class"], observations))
    assert result["field_evidence"]["fleet_class"]["value"] == "enterprise"


@pytest.fixture
def unit_root(tmp_path: Path) -> Path:
    """freight-carriers with one property declaring a synthetic unit."""
    spec = yaml.safe_load((CARTRIDGES / FREIGHT / "spec.yaml").read_bytes())
    for node in spec["ontology"]["nodes"]:
        for prop in node["properties"]:
            if prop["name"] == "power_units":
                prop["unit"] = "unit.a"
    (tmp_path / FREIGHT).mkdir()
    (tmp_path / FREIGHT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("unit", "fires"), [("unit.a", True), ("unit.b", False)], ids=["declared", "other"]
)
async def test_a_premise_on_another_unit_never_fires_a_rule(
    flag_on: None, unit_root: Path, unit: str, fires: bool
) -> None:
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a", unit=unit)]
    result, _seam = await _converge(unit_root, FREIGHT, _freight(["fleet_class"], observations))
    assert result["field_evidence"]["power_units"]["state"] == "observed"  # evidence kept
    derived = result["field_evidence"]["fleet_class"]
    assert (derived["state"] == "inferred") is fires


# ── E3 Q5 rerun: abstention unchanged ────────────────────────────────────────


async def test_q5_abstention_is_unchanged(flag_on: None) -> None:
    payload = {
        "contract": CONTRACT,
        "cartridge": {"id": L9, "version": "0.1.0"},
        "node": "RepositoryDependency",
        "targets": [{"field": "runtime_witness"}, {"field": "dependency_status"}],
        "observations": [_obs("declared_ref", "b" * 40, REF_A, "kind.declared")],
        "entity": {
            "id": "dependency:e5",
            "consumer_repository_id": "repo-a",
            "provider_repository_id": "repo-b",
            "consumer_revision": "a" * 40,
            "provider_revision": "b" * 40,
        },
        "object_type": "repositorydependency",
        "objective": "Measure abstention",
        "max_passes": 1,
    }
    result, _seam = await _converge(CARTRIDGES, L9, payload)
    for name in ("runtime_witness", "dependency_status"):
        assert result["field_evidence"][name]["state"] == "unknown"
    assert "absent" not in {str(v) for v in _walk(result["field_evidence"])}


# ── E4 rerun: the frozen E2 observations, flag on ────────────────────────────
# Verbatim copies of #556's frozen observation files (head
# 08780cf708e481fb761c545bc434971f35bc26ab), sha256-pinned. Once the files are
# on this branch, the copies must be byte-identical to them.
E2_OBSERVATIONS = Path(
    "docs/campaigns/eie-domain-neutral-dogfood-12-04-26/lanes/E2/run/observations"
)
FROZEN: dict[str, tuple[str, str]] = {
    "eie.856901f8.gate.1b599afb": (
        (
            '{"field":"declared_ref","source_kind":"l9.declared.contract","source_ref":"Quantum-L9/Enrichment.Inference.Engine@856901f889ea3e006e34aaee8539e0cf7445976d:docs/contracts/dependencies/constellation-gate.yaml#L13-L13;sha256=2bd444d5704d8b99823e4228997113b24e38f35014682de030a778b16c425d25","value":"#117"}\n'
            '{"field":"declared_ref","source_kind":"l9.declared.contract","source_ref":"Quantum-L9/Enrichment.Inference.Engine@856901f889ea3e006e34aaee8539e0cf7445976d:docs/contracts/dependencies/constellation-gate.yaml#L98-L98;sha256=72edf75e1182aa8d7a0fa1ecb5007f6c844f99c56dc50a8f257fd235d73eb125","value":"#117"}\n'
            '{"field":"implemented_ref","source_kind":"l9.configured.ci","source_ref":"Quantum-L9/Enrichment.Inference.Engine@856901f889ea3e006e34aaee8539e0cf7445976d:.github/workflows/ci.yml#L398-L398;sha256=d8ffa28a48bc2cd456965227315ec8d847600e9b3535c404060fbb5428895f87","value":"1b599afb19e82d973463f85f999cd690e258bc79"}\n'
            '{"field":"implemented_ref","source_kind":"l9.configured.ci","source_ref":"Quantum-L9/Enrichment.Inference.Engine@856901f889ea3e006e34aaee8539e0cf7445976d:.github/workflows/ci.yml#L693-L693;sha256=d8ffa28a48bc2cd456965227315ec8d847600e9b3535c404060fbb5428895f87","value":"1b599afb19e82d973463f85f999cd690e258bc79"}\n'
        ),
        "cc36f0a4741c47d6a2bc887414b7412513e659408572ba435b058d04bdb64f57",
    ),
    "gate.1b599afb.eie.856901f8": (
        (
            '{"field":"declared_ref","source_kind":"l9.declared.contract","source_ref":"Quantum-L9/Constellation.Gate@1b599afb19e82d973463f85f999cd690e258bc79:constellation-gate/src/constellation_gate/routing/action_ownership.py#L78-L78;sha256=5d3cc3fa598ed7e3824e731caad1f034d6d604fc340589f156c367081c77c080","value":"69cebd3"}\n'
            '{"field":"implemented_ref","source_kind":"l9.configured.ci","source_ref":"Quantum-L9/Constellation.Gate@1b599afb19e82d973463f85f999cd690e258bc79:.github/workflows/live-seam-nightly.yml#L92-L93;sha256=40e715af3b730e06895b257ec1d8b162000a06c0d29c6f54723bcb22e2dede65","value":"main"}\n'
        ),
        "0290a52f0e6d719cc70942ff8ed4327f7e68a535062ab280b8d5f590b49861c5",
    ),
}
FROZEN_KEYS = {
    "eie.856901f8.gate.1b599afb": (
        "Quantum-L9/Enrichment.Inference.Engine",
        "856901f889ea3e006e34aaee8539e0cf7445976d",
        "Quantum-L9/Constellation.Gate",
        "1b599afb19e82d973463f85f999cd690e258bc79",
    ),
    "gate.1b599afb.eie.856901f8": (
        "Quantum-L9/Constellation.Gate",
        "1b599afb19e82d973463f85f999cd690e258bc79",
        "Quantum-L9/Enrichment.Inference.Engine",
        "856901f889ea3e006e34aaee8539e0cf7445976d",
    ),
}
REQUESTED = (
    "declared_ref",
    "implemented_ref",
    "ci_witness_revision",
    "runtime_witness",
    "dependency_status",
)


def test_frozen_copies_are_the_pinned_e2_files() -> None:
    for subject, (text, digest) in FROZEN.items():
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == digest, subject
        path = REPO / E2_OBSERVATIONS / f"{subject}.observations.jsonl"
        if path.exists():
            assert path.read_text(encoding="utf-8") == text, subject


async def _frozen(subject: str) -> tuple[dict[str, Any], list[dict[str, Any]], ProviderSeam]:
    observations = [json.loads(line) for line in FROZEN[subject][0].splitlines()]
    consumer, consumer_rev, provider, provider_rev = FROZEN_KEYS[subject]
    payload = {
        "contract": CONTRACT,
        "cartridge": {"id": L9, "version": "0.1.0"},
        "node": "RepositoryDependency",
        "targets": [{"field": name} for name in REQUESTED],
        "observations": observations,
        "entity": {
            "id": f"dependency:{subject}",
            "consumer_repository_id": consumer,
            "provider_repository_id": provider,
            "consumer_revision": consumer_rev,
            "provider_revision": provider_rev,
        },
        "object_type": "repositorydependency",
        "objective": "Measure the frozen E2 observations",
        "max_passes": 1,
    }
    result, seam = await _converge(CARTRIDGES, L9, payload)
    return result, observations, seam


@pytest.mark.parametrize("subject", sorted(FROZEN_KEYS))
async def test_e4_frozen_run_flag_on(subject: str, flag_on: None) -> None:
    """Qualification as before; inference still empty (no rule); no provider pass."""
    result, observations, seam = await _frozen(subject)
    evidence = result["field_evidence"]

    assert seam.calls == 0  # repair 5: $0 without relying on the stub
    # Acquisition -> qualification: each observed field observed with E2's value
    # and every one of its refs (Q1 unchanged on real data).
    by_field: dict[str, list[dict[str, Any]]] = {}
    for o in observations:
        by_field.setdefault(o["field"], []).append(o)
    for name, stated in by_field.items():
        entry = evidence[name]
        assert entry["state"] == "observed"
        assert entry["value"] == stated[0]["value"]
        assert [s["source_ref"] for s in entry["sources"]] == [o["source_ref"] for o in stated]
        assert entry["confidence"] is None
        assert "superseded" not in entry and "inadmissible_sources" not in entry
    # Inference: l9-org-eie declares no rule, so EIE still derives nothing.
    assert all(e["derivation"] is None for e in evidence.values())
    assert evidence["dependency_status"]["state"] == "unknown"
    assert result["fields"] == {}
    # C3 and A7 unchanged.
    assert "l9.executed.ci" not in {str(v) for v in _walk(evidence)}
    for name in ("ci_witness_revision", "runtime_witness", "dependency_status"):
        assert evidence[name]["state"] == "unknown"


@pytest.mark.parametrize("subject", sorted(FROZEN_KEYS))
async def test_e4_frozen_qualification_is_identical_with_the_flag_off(
    subject: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On this data the flag changes only the provider pass, never the evidence."""
    monkeypatch.setattr(get_settings(), FLAG, False)
    off, _obs_, off_seam = await _frozen(subject)
    monkeypatch.setattr(get_settings(), FLAG, True)
    on, _obs_, on_seam = await _frozen(subject)
    assert on["field_evidence"] == off["field_evidence"]
    assert (off_seam.calls, on_seam.calls) == (1, 0)
