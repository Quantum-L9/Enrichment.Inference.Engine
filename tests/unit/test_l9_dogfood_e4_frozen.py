"""E4 measurement: the frozen E2 observations through the existing converge path.

Campaign eie-domain-neutral-dogfood, lane E4. The input is the E2 frozen run (#556,
`lanes/E2/run/observations/`), read from the tree and pinned by sha256. Each
observation is sent unchanged as a request v2.1 observation to the real
`handle_converge` -> `run_convergence_loop` -> `_as_response_v2` path, against the
`l9-org-eie` cartridge (E1, #551).

Each test asserts what EIE does today. A test that documents a gap passes because
it asserts the gap exists. Nothing is skipped, xfailed or tuned: the cartridge is
E1's spec byte for byte, and no rule is added to make one fire. Results are written
up in docs/campaigns/eie-domain-neutral-dogfood-12-04-26/lanes/E4/REPORT.md.

C1/C4 keep three contributions apart: acquisition (what E2 supplied),
qualification (what EIE typed), and inference (what EIE derived beyond its inputs).
These tests measure each separately and assert the inference column is empty.

Only the provider seam, persistence, Gate and event sinks are stubbed (A4): no
network and no spend. These tests compare no value with any other and state no
dependency conclusion; Q-E1 and Q-E2 are not answered here.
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

from app.engines.domain_yaml_reader import DomainYamlReader, validate_native_spec
from app.models.schemas import EnrichResponse

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
RUN = REPO / "docs/campaigns/eie-domain-neutral-dogfood-12-04-26/lanes/E2/run"
OBSERVATIONS = RUN / "observations"
CARTRIDGES = REPO / "tests/fixtures/cartridges"
L9 = "l9-org-eie"
NODE = "RepositoryDependency"
CONTRACT = "eie.converge.request/v2"
FIELDS = ("declared_ref", "implemented_ref", "ci_witness_revision", "runtime_witness")
STATUS = "dependency_status"
REQUESTED = (*FIELDS, STATUS)

# The E2 frozen run at #556 head 08780cf708e481fb761c545bc434971f35bc26ab.
# A mismatch means the input changed under this measurement.
E2_RUN_HEAD = "08780cf708e481fb761c545bc434971f35bc26ab"
OBSERVATION_SHA256 = {
    "eie.856901f8.gate.1b599afb.observations.jsonl": (
        "cc36f0a4741c47d6a2bc887414b7412513e659408572ba435b058d04bdb64f57"
    ),
    "gate.1b599afb.eie.856901f8.observations.jsonl": (
        "0290a52f0e6d719cc70942ff8ed4327f7e68a535062ab280b8d5f590b49861c5"
    ),
}
SHA256SUMS_SHA256 = "02a0bbcd7583360ab6f238752db4ada06ea588ffc4fdd383471cc21bd7feb7c4"


# ── Input pins ───────────────────────────────────────────────────────────────


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_frozen_observations_are_the_pinned_e2_run() -> None:
    """The E2 files are byte-identical to the frozen run this measurement read."""
    assert {p.name for p in OBSERVATIONS.glob("*.observations.jsonl")} == set(OBSERVATION_SHA256)
    for name, digest in OBSERVATION_SHA256.items():
        assert _sha256(OBSERVATIONS / name) == digest, name
    assert _sha256(OBSERVATIONS / "SHA256SUMS") == SHA256SUMS_SHA256
    sums = dict(
        reversed(line.split("  ", 1))
        for line in (OBSERVATIONS / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    )
    assert sums == OBSERVATION_SHA256
    assert json.loads((RUN / "run_record.json").read_text())["sha256sums_sha256"] == (
        SHA256SUMS_SHA256
    )


def _run_record() -> dict[str, Any]:
    record = json.loads((RUN / "run_record.json").read_text(encoding="utf-8"))
    assert isinstance(record, dict)
    return record


def _subjects() -> dict[str, list[dict[str, Any]]]:
    """Subject id -> its observations, each exactly as E2 wrote it."""
    subjects: dict[str, list[dict[str, Any]]] = {}
    for name in sorted(OBSERVATION_SHA256):
        lines = (OBSERVATIONS / name).read_text(encoding="utf-8").splitlines()
        subjects[name.removesuffix(".observations.jsonl")] = [json.loads(x) for x in lines]
    return subjects


def _revision(prefix: str) -> tuple[str, str]:
    """(repository, full revision) of the one pinned input whose revision has `prefix`."""
    matches = [(r, sha) for r, sha in _run_record()["inputs"].items() if sha.startswith(prefix)]
    assert len(matches) == 1, prefix
    return matches[0]


def _key(subject: str) -> dict[str, str]:
    """The four-part E1 key for `<consumer>.<rev8>.<provider>.<rev8>`."""
    _consumer, consumer_rev, _provider, provider_rev = subject.split(".")
    consumer, consumer_sha = _revision(consumer_rev)
    provider, provider_sha = _revision(provider_rev)
    return {
        "consumer_repository_id": consumer,
        "provider_repository_id": provider,
        "consumer_revision": consumer_sha,
        "provider_revision": provider_sha,
    }


# ── l9-org-eie: E1 (#551) is not on this stack ───────────────────────────────
# Verbatim copy of tests/fixtures/cartridges/l9-org-eie/spec.yaml at #551 head
# 7f3d5f3c34b9682a5f2fc7a9a80dee815f7ee8bb, materialized in tmp_path only. Once
# the fixture is on this branch, the copy must be byte-identical to it.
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
    assert hashlib.sha256(L9_SPEC.encode("utf-8")).hexdigest() == L9_SPEC_SHA256
    spec = yaml.safe_load(L9_SPEC)
    assert validate_native_spec(spec, L9) == spec
    assert spec["inference_rules"] == []  # untuned: no rule added for this measurement


def test_l9_org_eie_copy_matches_the_fixture_when_present() -> None:
    fixture = CARTRIDGES / L9 / "spec.yaml"
    if fixture.exists():
        assert fixture.read_text(encoding="utf-8") == L9_SPEC
    else:
        assert not (CARTRIDGES / L9).exists()  # E1 owns it; this lane never writes it


# ── Harness: the real handler, providers stubbed out (A4) ────────────────────


class ProviderSeam:
    """Stands in for `enrich_entity`: returns no fields, counts every call."""

    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, *_args: Any, **_kwargs: Any) -> EnrichResponse:
        self.calls += 1
        return EnrichResponse(state="completed", fields={}, confidence=0.0, tokens_used=0)


async def _converge(
    root: Path, subject: str, key: dict[str, str], observations: list[dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any], ProviderSeam]:
    from app.engines import handlers
    from app.services.side_effect_coordinator import get_side_effect_coordinator

    payload = {
        "contract": CONTRACT,
        "cartridge": {"id": L9, "version": "0.1.0"},
        "node": NODE,
        "targets": [{"field": name} for name in REQUESTED],
        "observations": observations,
        "entity": {"id": f"dependency:{subject}", **key},
        "object_type": NODE.lower(),
        "objective": "Measure the frozen E2 observations",
        "max_passes": 1,
    }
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
            result = await handlers.handle_converge(L9, payload)
        finally:
            get_side_effect_coordinator().reset_for_tests()
    router_factory.return_value.notify_graph_sync.assert_not_called()  # no graph write (A9)
    return result, seen, seam


def _walk(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def _refs(entry: dict[str, Any]) -> list[str]:
    """Every source_ref an evidence entry carries, conflict candidates included."""
    sources = list(entry.get("sources") or [])
    for candidate in (entry.get("conflict") or {}).get("candidates", []):
        sources.extend(candidate.get("sources") or [])
    return [s["source_ref"] for s in sources]


@pytest.fixture
async def frozen(l9_root: Path) -> dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]]:
    """Every E2 subject, run once through the real path."""
    runs = {}
    for subject, observations in _subjects().items():
        runs[subject] = await _converge(l9_root, subject, _key(subject), observations)
    return runs


# ── Acquisition: what E2 supplied ────────────────────────────────────────────


def test_acquisition_is_six_observations_two_fields_two_classes() -> None:
    subjects = _subjects()
    observations = [o for obs in subjects.values() for o in obs]
    assert len(observations) == 6
    assert {o["field"] for o in observations} == {"declared_ref", "implemented_ref"}
    assert {o["source_kind"] for o in observations} == {
        "l9.declared.contract",
        "l9.configured.ci",
    }
    # C1: E2 supplied values only; no classification, staleness or status member.
    assert all(set(o) == {"field", "source_kind", "source_ref", "value"} for o in observations)


# ── Q1 on real data: typed evidence, exact source_ref ────────────────────────


async def test_q1_every_frozen_observation_is_typed_evidence_with_its_exact_ref(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    for subject, observations in _subjects().items():
        result, seen, _seam = frozen[subject]
        assert seen["observations"] == tuple(observations)  # sent unchanged
        evidence = result["field_evidence"]
        for observation in observations:
            entry = evidence[observation["field"]]
            sources = [s for s in entry["sources"] if s["source_ref"] == observation["source_ref"]]
            assert len(sources) == 1, (subject, observation["source_ref"])
            (source,) = sources
            assert source["source_type"] == "request_observation"
            assert source["method"] == observation["source_kind"]
            assert source["independent"] is None
        # Every ref EIE reports for a subject is one E2 supplied for it.
        reported = {ref for e in evidence.values() for ref in _refs(e)}
        assert reported == {o["source_ref"] for o in observations}


# ── Per subject, per requested field: value, state, confidence ───────────────


def _table(result: dict[str, Any]) -> dict[str, tuple[Any, str, Any, int]]:
    """Requested field -> (value, state, confidence, number of source_refs)."""
    return {
        name: (
            result["field_evidence"][name].get("value"),
            result["field_evidence"][name]["state"],
            result["field_evidence"][name]["confidence"],
            len(_refs(result["field_evidence"][name])),
        )
        for name in REQUESTED
    }


async def test_per_subject_output_is_qualification_only(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    """Each observed field is `observed` with E2's value; everything else is `unknown`.

    The values compared here are E2's own, taken from the observations, never
    restated literals: EIE's output adds a state, keeps the value, and asserts nothing.
    """
    for subject, observations in _subjects().items():
        result, _seen, _seam = frozen[subject]
        table = _table(result)
        by_field: dict[str, list[dict[str, Any]]] = {}
        for observation in observations:
            by_field.setdefault(observation["field"], []).append(observation)
        for name in REQUESTED:
            value, state, confidence, n_refs = table[name]
            assert confidence is None  # no source stated one, and EIE assigns none
            stated = by_field.get(name, [])
            if not stated:
                assert (value, state, n_refs) == (None, "unknown", 0), (subject, name)
                continue
            values = {json.dumps(o["value"]) for o in stated}
            assert len(values) == 1  # E2 supplied one value per field per subject
            assert (state, value, n_refs) == ("observed", stated[0]["value"], len(stated))
        assert result["fields"] == {}  # observations are never admitted


# ── Inference: does EIE derive any dependency_status? ────────────────────────


async def test_no_dependency_status_is_derived_from_the_frozen_run(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    """E3's prediction holds on real data: inference adds nothing (empty column)."""
    for subject in _subjects():
        result, seen, _seam = frozen[subject]
        status = result["field_evidence"][STATUS]
        assert status["state"] == "unknown"
        assert status["derivation"] is None
        assert all(e["derivation"] is None for e in result["field_evidence"].values())
        assert not any(e["state"] == "inferred" for e in result["field_evidence"].values())
        assert all(
            not entry.get("inference_provenance") for entry in result.get("inferences") or []
        )
        # Why (E3 Q2): no observation is a fact inference can read.
        assert set(seen["request"].entity) == {"id", *_key(subject)}


# ── C3: configured CI is never reported as executed ──────────────────────────


async def test_c3_configured_ci_is_never_executed(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    for subject in _subjects():
        result, _seen, _seam = frozen[subject]
        evidence = result["field_evidence"]
        methods = {
            s.get("method") for e in evidence.values() for s in _walk(e) if isinstance(s, dict)
        }
        assert "l9.executed.ci" not in methods
        assert evidence["ci_witness_revision"]["state"] == "unknown"
        assert evidence["ci_witness_revision"]["sources"] == []
        # Configured CI stays configured, on the field E2 put it on.
        for name, entry in evidence.items():
            for ref_method in {s["method"] for s in entry["sources"]}:
                if ref_method == "l9.configured.ci":
                    assert name == "implemented_ref"


# ── A7: no evidence is `unknown`, never `absent` ─────────────────────────────


def _probe_subjects() -> list[str]:
    """Pinned inputs E2 produced no subject for, as providers of the run's consumer.

    A probe asserts no dependency. It only asks what EIE reports with no evidence.
    """
    record = _run_record()
    consumer = record["consumer"]["repository"]
    covered = {_key(s)["provider_repository_id"] for s in _subjects()}
    probes = []
    for repository, sha in sorted(record["inputs"].items()):
        if repository == consumer or repository in covered:
            continue
        probes.append(f"probe.{record['inputs'][consumer][:8]}.probe.{sha[:8]}")
    return probes


async def test_a7_subjects_without_evidence_are_unknown_never_absent(l9_root: Path) -> None:
    probes = _probe_subjects()
    assert len(probes) == 3  # the three pinned inputs E2 cited nothing for
    for subject in probes:
        result, _seen, _seam = await _converge(l9_root, subject, _key(subject), [])
        for name in REQUESTED:
            entry = result["field_evidence"][name]
            assert entry["state"] == "unknown", (subject, name)
            assert entry["unknown_reason"]
            assert entry["sources"] == []
        assert "absent" not in {str(v) for v in _walk(result["field_evidence"])}


async def test_a7_frozen_subjects_report_missing_fields_unknown_never_absent(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    for subject in _subjects():
        result, _seen, _seam = frozen[subject]
        for name in ("ci_witness_revision", "runtime_witness", STATUS):
            assert result["field_evidence"][name]["state"] == "unknown"
        assert "absent" not in {str(v) for v in _walk(result["field_evidence"])}


# ── Auditor's case: one value from two sources ───────────────────────────────


async def test_one_value_from_two_sources_is_one_observed_entry_with_both_refs(
    l9_root: Path,
) -> None:
    """Synthetic: two sources state the same value. One entry, two refs, no confidence gain."""
    subject = f"probe.{'a' * 8}.probe.{'b' * 8}"
    key = {
        "consumer_repository_id": "repo-a",
        "provider_repository_id": "repo-b",
        "consumer_revision": "a" * 40,
        "provider_revision": "b" * 40,
    }
    ref_1 = "repo-a@" + "a" * 40 + ":one.yaml#L1-L1;sha256=" + "1" * 64
    ref_2 = "repo-a@" + "a" * 40 + ":two.yaml#L1-L1;sha256=" + "2" * 64
    observations = [
        {
            "field": "declared_ref",
            "value": "v1",
            "source_kind": "l9.declared.contract",
            "source_ref": ref_1,
        },
        {
            "field": "declared_ref",
            "value": "v1",
            "source_kind": "l9.declared.contract",
            "source_ref": ref_2,
        },
    ]
    result, _seen, _seam = await _converge(l9_root, subject, key, observations)

    entry = result["field_evidence"]["declared_ref"]
    assert entry["state"] == "observed"
    assert entry["value"] == "v1"
    assert entry["confidence"] is None  # agreement never manufactures confidence (A5)
    assert entry["conflict"] is None
    assert [s["source_ref"] for s in entry["sources"]] == [ref_1, ref_2]
    assert all(s["independent"] is None for s in entry["sources"])


async def test_the_same_case_on_real_data(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    """Every frozen field stated twice with one value is one entry carrying both refs."""
    for subject, observations in _subjects().items():
        result, _seen, _seam = frozen[subject]
        by_field: dict[str, list[str]] = {}
        for o in observations:
            by_field.setdefault(o["field"], []).append(o["source_ref"])
        for name, refs in by_field.items():
            entry = result["field_evidence"][name]
            assert entry["state"] == "observed"
            assert [s["source_ref"] for s in entry["sources"]] == refs


# ── A4: zero spend ───────────────────────────────────────────────────────────


async def test_a4_the_provider_seam_is_the_stub(
    frozen: dict[str, tuple[dict[str, Any], dict[str, Any], ProviderSeam]],
) -> None:
    """The loop still plans one provider pass per subject (E3 A4 finding); the stub absorbs it."""
    for subject in _subjects():
        _result, _seen, seam = frozen[subject]
        assert seam.calls == 1
