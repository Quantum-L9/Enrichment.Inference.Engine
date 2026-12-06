"""E3 measurement: what the existing converge path does with request v2.1 observations.

Campaign eie-domain-neutral-dogfood, lane E3 (ROADMAP E3; ACCEPTANCE A6, A6b, A7,
A8, A11; DECISIONS C4). Measurement only: OD-4 is deferred, so nothing here
repairs the engine. Each test asserts what the path does today. A test that
documents a gap passes because it asserts the gap exists; none is skipped or
xfailed, and A8 is never faked. The written verdicts are in
docs/campaigns/eie-domain-neutral-dogfood-12-04-26/lanes/E3/REPORT.md.

C4 separates two things, and so do these tests:

* observation processing (Q1, Q4, Q5): what an observation becomes as evidence;
* inference (Q2, Q3): whether a rule can stand on it, and what lineage survives.

The real handler and loop run in-process (`handle_converge` -> `run_convergence_loop`
-> `_as_response_v2` -> `observation_evidence`). The provider seam is replaced by
a stub that returns nothing and counts its calls; persistence, Gate and the event
sinks are mocked. There is no network and no spend. Every source_ref and repository
name is synthetic (C2): nothing here states a conclusion about a real repository.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from app.engines.domain_yaml_reader import DomainYamlReader, validate_native_spec
from app.models.schemas import EnrichResponse

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
FREIGHT = "freight-carriers"
L9 = "l9-org-eie"
CONTRACT = "eie.converge.request/v2"

# Synthetic coordinates in the E2 `source_ref` convention. No real repository (C2).
REF_A = "repo-a@" + "a" * 40 + ":contracts/peer.yaml#L3-L4;sha256=" + "1" * 64
REF_B = "repo-a@" + "a" * 40 + ":src/client.py#L10-L10;sha256=" + "2" * 64
REF_C = "repo-a@" + "a" * 40 + ":.ci/run.json#L1-L9;sha256=" + "3" * 64


# ── l9-org-eie: E1 (#551) not merged yet ─────────────────────────────────────
# Verbatim copy of tests/fixtures/cartridges/l9-org-eie/spec.yaml at #551 head
# 7f3d5f3c34b9682a5f2fc7a9a80dee815f7ee8bb (sha256 below). It is materialized in
# tmp_path only; the fixture itself is never moved or edited. Once #551 merges,
# `test_l9_org_eie_copy_matches_the_fixture` compares the two byte for byte.
L9_SPEC_SHA256 = "9eae6d9f78f9a00041107e02750153490bad63f9afe6895f2f37fed70baeb024"
L9_SPEC = """\
name: l9-org-eie
version: "0.1.0"
description: >
  TEST-ONLY reference cartridge for campaign eie-domain-neutral-dogfood lane E1
  (tests/contracts/test_l9_org_eie_cartridge.py). L9 organization domain: one
  dependency between two repositories at two exact revisions. Not a tenant, not
  under `domains/`, never published, no sync endpoint. The id is distinct from
  CEG's `l9-org` design pack (OD-2); the meaning is shared (C6) and every term is
  mapped in MAPPING.md beside this file. It states no expected conclusion about
  any real repository pair (C2).

ontology:
  nodes:
  # Keyed by (consumer, provider, consumer revision, provider revision): the
  # composite key is declared below in `semantic_registry`, not by a surrogate id.
  - label: RepositoryDependency
    description: >
      A consumer repository at one revision depending on a provider repository
      at one revision. Every non-key field is a value a source states, except
      `dependency_status`, which only inference may set.
    properties:
    - {name: consumer_repository_id, type: string, required: true}
    - {name: provider_repository_id, type: string, required: true}
    # Full 40-hex commit SHAs of the two endpoints of this dependency.
    - {name: consumer_revision, type: string, required: true}
    - {name: provider_revision, type: string, required: true}
    # The provider revision or version the consumer's contract/registry declares
    # (source_kind l9.declared.contract).
    - {name: declared_ref, type: string}
    # The provider revision the consumer's code or configuration pins
    # (source_kind l9.implemented.code).
    - {name: implemented_ref, type: string}
    # The provider revision a completed, successful CI run on the consumer
    # revision executed against (source_kind l9.executed.ci). CI configuration
    # alone (l9.configured.ci) is never this field's evidence (C3).
    - {name: ci_witness_revision, type: string}
    # A deployed-runtime witness (source_kind l9.demonstrated.runtime). None is
    # available offline; its absence is `unknown`, never inferred.
    - {name: runtime_witness, type: string}
    # Inferred only. There is deliberately no `absent` value: missing evidence
    # is `unknown` (A7). `conflicting` is a simultaneous contradiction, never a
    # temporally stale declaration (`stale`) (C3, A6, A6b).
    - name: dependency_status
      type: enum
      values: [consistent, stale, conflicting, unknown]
    enrichment_hints:
      objective_template: "Establish the evidence for one repository dependency at two exact revisions"
      priority_fields:
      - declared_ref
      - implemented_ref
      - ci_witness_revision
      - runtime_witness

semantic_registry:
  enabled: true
  canonical_entities:
  - entity_type: RepositoryDependency
    resolution_strategy: exact
    resolution_threshold: 1.0
    key_fields:
    - consumer_repository_id
    - provider_repository_id
    - consumer_revision
    - provider_revision

# No inference rule derives `dependency_status` yet, on purpose. A rule may only
# derive it from qualified premises, and the existing rule schema cannot state
# one: a condition compares a single body field with a literal, so it can name
# neither an observation's `source_kind`/`source_ref` nor another field (for
# example `declared_ref` against `provider_revision`), and it has no absence
# test. Any rule written today would either embed a repository-specific
# revision (C2) or treat bare presence as qualification (a workaround, C4).
# The cartridge therefore abstains on every input. MAPPING.md "Open for E3"
# records the exact gaps; OD-4 is deferred.
inference_rules: []
"""


@pytest.fixture
def l9_root(tmp_path: Path) -> Path:
    root = tmp_path / "cartridges"
    (root / L9).mkdir(parents=True)
    (root / L9 / "spec.yaml").write_text(L9_SPEC, encoding="utf-8")
    return root


def test_l9_org_eie_copy_is_the_e1_spec() -> None:
    """The inline copy is exactly #551's spec, and it is a valid native spec."""
    assert hashlib.sha256(L9_SPEC.encode("utf-8")).hexdigest() == L9_SPEC_SHA256
    spec = yaml.safe_load(L9_SPEC)
    assert validate_native_spec(spec, L9) == spec


def test_l9_org_eie_copy_matches_the_fixture() -> None:
    """After #551 merges the fixture exists, and the copy must be byte-identical to it."""
    fixture = CARTRIDGES / L9 / "spec.yaml"
    if fixture.exists():
        assert fixture.read_text(encoding="utf-8") == L9_SPEC
    else:
        # Before #551 merges: the E1 lane owns the fixture; this lane never writes it.
        assert not (CARTRIDGES / L9).exists()


# ── Harness: the real handler, providers stubbed out ─────────────────────────


class ProviderSeam:
    """Stands in for `enrich_entity`: returns no fields, counts every call."""

    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, *_args: Any, **_kwargs: Any) -> EnrichResponse:
        self.calls += 1
        return EnrichResponse(state="completed", fields={}, confidence=0.0, tokens_used=0)


async def _converge(
    root: Path, cartridge: str, payload: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], ProviderSeam]:
    """Run `handle_converge` in-process; return (response, loop kwargs, provider seam)."""
    from app.engines import handlers
    from app.services.side_effect_coordinator import get_side_effect_coordinator

    seam = ProviderSeam()
    seen: dict[str, Any] = {}
    real_loop = handlers.run_convergence_loop

    async def spy_loop(**kwargs: Any) -> EnrichResponse:
        seen.update(kwargs)
        return await real_loop(**kwargs)

    with (
        patch("app.engines.handlers._domain_reader", DomainYamlReader(root)),
        patch("app.engines.handlers.run_convergence_loop", spy_loop),
        patch(
            "app.engines.enrichment_orchestrator.enrich_entity", AsyncMock(side_effect=seam.reply)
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
    # Nothing left the process: the only provider seam is the stub.
    router_factory.return_value.notify_graph_sync.assert_not_called()
    return result, seen, seam


def _obs(field: str, value: Any, ref: str, kind: str, **extra: Any) -> dict[str, Any]:
    return {"field": field, "value": value, "source_kind": kind, "source_ref": ref, **extra}


def _freight(
    targets: list[str],
    observations: list[dict[str, Any]],
    entity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "contract": CONTRACT,
        "cartridge": {"id": FREIGHT, "version": "0.1.0"},
        "node": "Carrier",
        "targets": [{"field": name} for name in targets],
        "observations": observations,
        "entity": {"id": "carrier:e3", "legal_name": "Synthetic Carrier", **(entity or {})},
        "object_type": "carrier",
        "objective": "Measure observation handling",
        "max_passes": 1,
    }


def _l9(targets: list[str], observations: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "contract": CONTRACT,
        "cartridge": {"id": L9, "version": "0.1.0"},
        "node": "RepositoryDependency",
        "targets": [{"field": name} for name in targets],
        "observations": observations,
        "entity": {
            "id": "dependency:e3",
            "consumer_repository_id": "repo-a",
            "provider_repository_id": "repo-b",
            "consumer_revision": "a" * 40,
            "provider_revision": "b" * 40,
        },
        "object_type": "repositorydependency",
        "objective": "Measure observation handling",
        "max_passes": 1,
    }


def _inference_provenance(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for entry in result.get("inferences") or []:
        merged.update(entry.get("inference_provenance", {}))
    return merged


def _walk(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


# ── Q1: observations become typed evidence, source_ref preserved ─────────────


async def test_q1_observations_become_typed_evidence_with_exact_source_ref(
    l9_root: Path,
) -> None:
    """YES. Each observation is `observed`, unadmitted, independent:null, ref verbatim."""
    stated_at = "2026-11-01T10:00:00+00:00"
    observations = [
        _obs("declared_ref", "b" * 40, REF_A, "l9.declared.contract", observed_at=stated_at),
        _obs("implemented_ref", "b" * 40, REF_B, "l9.implemented.code"),
    ]
    result, seen, seam = await _converge(
        l9_root, L9, _l9(["declared_ref", "implemented_ref"], observations)
    )

    assert seen["observations"] == tuple(observations)
    assert result["contract_version"] == "eie.converge.response/v2"
    evidence = result["field_evidence"]
    for observation in observations:
        entry = evidence[observation["field"]]
        assert entry["state"] == "observed"
        assert entry["admitted"] is False
        assert entry["value"] == observation["value"]
        assert entry["confidence"] is None  # nothing stated, nothing assigned
        assert entry["derivation"] is None
        (source,) = entry["sources"]
        assert source["source_type"] == "request_observation"
        assert source["source_ref"] == observation["source_ref"]  # byte-exact
        assert source["method"] == observation["source_kind"]  # authority class kept
        assert source["independent"] is None
    assert evidence["declared_ref"]["sources"][0]["observed_at"] == stated_at
    # Never admitted: no observation reaches the answer's fields.
    assert "declared_ref" not in result["fields"]
    assert "implemented_ref" not in result["fields"]
    # Finding for A4: an observation-only request still plans a provider pass. The
    # loop reaches the provider seam once (max_passes=1); only the stub keeps it $0.
    assert seam.calls == 1


async def test_q1_disagreeing_observations_stay_conflicting_unresolved(l9_root: Path) -> None:
    """YES. Two values for one field: `conflicting`, both candidates, resolution null."""
    observations = [
        _obs("declared_ref", "b" * 40, REF_A, "l9.declared.contract"),
        _obs("declared_ref", "c" * 40, REF_B, "l9.implemented.code"),
    ]
    result, _seen, _seam = await _converge(l9_root, L9, _l9(["declared_ref"], observations))

    entry = result["field_evidence"]["declared_ref"]
    assert entry["state"] == "conflicting"
    assert entry["admitted"] is False
    assert entry["conflict"]["resolution"] is None
    candidates = entry["conflict"]["candidates"]
    assert [c["value"] for c in candidates] == ["b" * 40, "c" * 40]
    assert [c["sources"][0]["source_ref"] for c in candidates] == [REF_A, REF_B]


# ── Q2: can a rule read an observation-backed field as a premise? ────────────


async def test_q2_an_observation_is_not_a_rule_premise() -> None:
    """NO. The premise is observed with the value the rule needs; the rule does not fire.

    freight-carriers `fleet-class-enterprise` fires on power_units >= 500. The
    observation carries 820, but observations are folded in only after the loop
    (`_as_response_v2`), never into `known_fields`, which is what inference reads.
    """
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a")]
    result, seen, _seam = await _converge(
        CARTRIDGES, FREIGHT, _freight(["fleet_class"], observations)
    )

    assert seen["observations"] == tuple(observations)
    assert "power_units" not in seen["request"].entity  # kept out of the body by design
    assert _inference_provenance(result) == {}
    assert result["field_evidence"]["power_units"]["state"] == "observed"
    assert result["field_evidence"]["fleet_class"]["state"] == "unknown"
    assert "fleet_class" not in result["fields"]


async def test_q2_control_the_same_value_in_the_body_does_fire() -> None:
    """Control: the same value as a body field is a premise, so the rule is wired."""
    result, _seen, _seam = await _converge(
        CARTRIDGES, FREIGHT, _freight(["fleet_class"], [], entity={"power_units": 820})
    )

    assert result["fields"]["fleet_class"] == "enterprise"
    assert _inference_provenance(result)["fleet_class"]["rule_id"] == "fleet-class-enterprise"


# ── Q3: does a derived value carry rule id, version and premise source_refs? ─


async def test_q3_derivation_names_rule_and_version_but_no_premise_source_ref() -> None:
    """PARTIAL. Rule id and version: yes. Premise source_refs: no (A8 NOT MET).

    The premise is a body value that the consumer also observed, with REF_A. The
    observation's source_ref sits on the premise's own evidence entry. Nothing in
    the derived entry links to it: `inputs` holds field names only.
    """
    observations = [_obs("power_units", 820, REF_A, "fixture.kind.a")]
    result, _seen, _seam = await _converge(
        CARTRIDGES,
        FREIGHT,
        _freight(["fleet_class", "power_units"], observations, entity={"power_units": 820}),
    )

    derived = result["field_evidence"]["fleet_class"]
    assert derived["state"] == "inferred"
    assert derived["derivation"] == {
        "method": "fleet-class-enterprise",
        "rule_or_model_version": "freight-carriers-inference-0.1.0",
        "inputs": ["power_units"],
        "kb_fragment_ids": [],
    }
    assert derived["sources"] == []
    # The gap, asserted: REF_A appears nowhere in the derived entry.
    assert REF_A not in list(_walk(derived))
    # ...though it is preserved on the premise's own entry.
    premise_refs = [s["source_ref"] for s in result["field_evidence"]["power_units"]["sources"]]
    assert REF_A in premise_refs
    # The loop's own record names input values and confidences, still no source_ref.
    record = _inference_provenance(result)["fleet_class"]
    assert record["inputs"] == {"power_units": 820}
    assert REF_A not in list(_walk(record))
    # A5 holds on this path: confidence never exceeds the weakest input or the rule.
    assert record["confidence"] <= min(
        [record["rule_confidence"], *record["input_confidence"].values()]
    )


# ── Q4: stale declaration vs simultaneous contradiction (A6 / A6b) ───────────


async def test_q4_stale_and_simultaneous_are_not_kept_distinct(l9_root: Path) -> None:
    """NO (A6 NOT MET; A6b MET). Both cases become the same `conflicting` shape.

    Stale: an older declaration and a later one disagree, at different times.
    Simultaneous: two sources disagree at the same time. The existing qualifier
    groups by value and unit only (`observation_evidence._value_key`), so the
    only difference in the output is the `observed_at` it copied through.
    """
    older, later = "2026-10-01T00:00:00+00:00", "2026-11-01T00:00:00+00:00"
    stale = [
        _obs("declared_ref", "b" * 40, REF_A, "l9.declared.contract", observed_at=older),
        _obs("declared_ref", "c" * 40, REF_B, "l9.declared.contract", observed_at=later),
    ]
    simultaneous = [
        _obs("declared_ref", "b" * 40, REF_A, "l9.declared.contract", observed_at=later),
        _obs("declared_ref", "c" * 40, REF_B, "l9.declared.contract", observed_at=later),
    ]
    stale_result, _s, _p = await _converge(l9_root, L9, _l9(["declared_ref"], stale))
    simul_result, _s, _p = await _converge(l9_root, L9, _l9(["declared_ref"], simultaneous))
    stale_entry = stale_result["field_evidence"]["declared_ref"]
    simul_entry = simul_result["field_evidence"]["declared_ref"]

    # A6b: a simultaneous contradiction stays conflicting, unresolved.
    assert simul_entry["state"] == "conflicting"
    assert simul_entry["conflict"]["resolution"] is None
    # A6 gap: the stale case is the same state, and nothing names it stale.
    assert stale_entry["state"] == "conflicting"
    assert stale_entry["conflict"]["resolution"] is None
    assert "stale" not in {str(v) for v in _walk(stale_entry)}

    def without_times(entry: dict[str, Any]) -> dict[str, Any]:
        return {
            **entry,
            "conflict": {
                **entry["conflict"],
                "candidates": [
                    {
                        **c,
                        "sources": [
                            {k: v for k, v in s.items() if k != "observed_at"} for s in c["sources"]
                        ],
                    }
                    for c in entry["conflict"]["candidates"]
                ],
            },
        }

    assert without_times(stale_entry) == without_times(simul_entry)


# ── Q5: abstention is `unknown`, never `absent` (A7) ─────────────────────────


async def test_q5_an_unevidenced_target_is_unknown_never_absent(l9_root: Path) -> None:
    """YES for requested targets. No runtime witness and no status rule: both `unknown`."""
    observations = [_obs("declared_ref", "b" * 40, REF_A, "l9.declared.contract")]
    result, _seen, _seam = await _converge(
        l9_root, L9, _l9(["runtime_witness", "dependency_status"], observations)
    )

    for name in ("runtime_witness", "dependency_status"):
        entry = result["field_evidence"][name]
        assert entry["state"] == "unknown"
        assert entry["admitted"] is False
        assert "value" not in entry or entry["value"] is None
        assert entry["unknown_reason"]  # a stated reason, never silence
        assert name not in result["fields"]
    assert "absent" not in {str(v) for v in _walk(result["field_evidence"])}


async def test_q5_a_field_neither_requested_nor_observed_has_no_entry(l9_root: Path) -> None:
    """Boundary: a field that is not a target and not observed gets no evidence entry.

    That is the contract (`observation_evidence` docstring: absence says nothing),
    not an `absent` verdict. A7 therefore holds only for fields a request targets.
    """
    result, _seen, _seam = await _converge(l9_root, L9, _l9(["declared_ref"], []))

    assert "ci_witness_revision" not in result["field_evidence"]
    assert result["field_evidence"]["declared_ref"]["state"] == "unknown"


# ── C2: nothing here names a real repository ─────────────────────────────────


def test_this_measurement_names_no_real_repository() -> None:
    """Every value the measurement sends (refs, entities, observations) is synthetic."""
    real = ("gate", "graphs", "inference.engine", "topology", "meta-injector", "quantum-l9")
    sent = [
        _l9(["declared_ref"], [_obs("declared_ref", "b" * 40, REF_A, "l9.declared.contract")]),
        _freight(["fleet_class"], [_obs("power_units", 820, REF_B, "fixture.kind.a")]),
        REF_C,
    ]
    texts = [str(v).lower() for v in _walk(sent) if isinstance(v, str)]
    assert [t for t in texts if any(name in t for name in real)] == []
