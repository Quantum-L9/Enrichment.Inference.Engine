"""`l9-ops` slice 2: the deterministic producer, and its real requests through converge.

Mission L9-DOMAIN-OPERATIONALIZATION-01, EIE slice 2. Two parts:

1. `tools/l9_ops_observation_requests.py` on synthetic evidence built under
   tmp_path, and on the committed copy of CEG's slice-1 evidence (replay).
2. The committed real requests, unchanged, through the real `handle_converge` ->
   `run_convergence_loop` -> `_as_response_v2` path in-process, against the
   `l9-ops` fixture cartridge, with L9_OBSERVATION_PREMISES_ENABLED on.

Each test asserts what EIE does. Only the provider seam, persistence, Gate and
event sinks are stubbed: no network and no spend. The provider seam counts calls.
No repository-specific conclusion is asserted: values are compared only with the
request that stated them.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import get_settings
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichResponse
from tools import l9_ops_observation_requests as producer

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
SLICE = REPO / "tests/fixtures/l9_ops_topology"
INPUTS = SLICE / "inputs"
FLAG = "l9_observation_premises_enabled"
DOMAIN_ID = "l9-ops"
# Count-derived fields: output -> (premise, rule_id, rule version).
COMPUTED = {
    "provides_capabilities": (
        "provided_capability_count",
        "repository-provides-capabilities",
        "l9-ops-inference-0.1.0",
    ),
    "has_observed_dependents": (
        "repository_dependent_count",
        "repository-has-observed-dependents",
        "l9-ops-inference-0.1.0",
    ),
    "has_observed_dependencies": (
        "repository_dependency_count",
        "repository-has-observed-dependencies",
        "l9-ops-inference-0.2.0",
    ),
}
# Kind-derived fields: output -> (kind, rule_id).
KIND_COMPUTED = {
    "provides_command_capability": ("command", "repository-provides-command-capability"),
    "provides_http_route_capability": (
        "http-route",
        "repository-provides-http-route-capability",
    ),
    "provides_library_export_capability": (
        "library-export",
        "repository-provides-library-export-capability",
    ),
}
ALL_COMPUTED = (
    set(COMPUTED)
    | set(KIND_COMPUTED)
    | {
        "has_multi_kind_capability_surface",
        "is_dependency_integration_point",
    }
)
# The run in CEG's tests/fixtures/l9_ops_topology/slice-1: the shape of a real one, every identifier replaced.
INPUT_SHA256 = {
    "batches.jsonl": "5e4ab01e90241d866c88c4cd8bea33da913ae13dca1f7679ee9e740f4d9bac36",
    "manifest.jsonl": "b7e9f2cbf593e2eea996a79ea2cb99816c56a725cae912d5def97c7556d1e355",
    "publication-index.jsonl": "dcfe4bf0c68fb8c50ae1628e7d76d09792198de6a3ef35e1d3b7b747f99a4ae2",
}
PUBLISHED = "2026-12-26T00:58:23Z"


# ── Synthetic evidence ───────────────────────────────────────────────────────

SYN_PUBLISHED = "2026-11-02T03:04:05Z"


def _packet(tag: str) -> tuple[str, str]:
    return f"packet:{tag * 64}", f"sha256:{tag * 64}"


def _synthetic(published_at: str = SYN_PUBLISHED) -> dict[str, list[dict[str, Any]]]:
    """Three repositories: one provides and is depended on, one depends, one has no edge."""
    (pa, da), (pb, db), (pc, dc) = _packet("a"), _packet("b"), _packet("c")

    def repo(name: str, packet: str) -> dict[str, Any]:
        return {
            "observed_at": published_at,
            "packet_id": packet,
            "publication_run_id": "7",
            "record_ref": f"topology:{packet}:repository-records#sha256:{'9' * 64}",
            "repository_id": f"repo:synthetic/{name}",
            "revision": f"git:{name[0] * 40}",
            "source_class": "compiled",
        }

    def edge(packet: str, number: int, source: str, target: str, conf: float) -> dict[str, Any]:
        return {
            "assertion_status": "observed",
            "confidence": conf,
            "evidence_ref": f"topology:{packet}/edge:{number:064d}",
            "from_id": source,
            "polarity": "positive",
            "source_ref": f"topology:{packet}:file:1",
            "source_revision": "git:" + "0" * 40,
            "to_id": target,
        }

    alpha, beta = "repo:synthetic/alpha", "repo:synthetic/beta"
    payloads = [
        {
            "entity_type": "repositories",
            "batch": [repo("alpha", pa), repo("beta", pb), repo("gamma", pc)],
        },
        {
            "entity_type": "capabilities",
            "batch": [
                {"capability_id": "capability:command:1", "capability_kind": "command"},
                {"capability_id": "capability:http-route:2", "capability_kind": "http-route"},
            ],
        },
        {
            "entity_type": "provides",
            "batch": [
                edge(pa, 1, alpha, "capability:command:1", 0.9),
                edge(pa, 2, alpha, "capability:http-route:2", 0.7),
            ],
        },
        {
            "entity_type": "depends-on",
            # Two edges to one target: one distinct dependency, best confidence 0.9.
            "batch": [edge(pb, 3, beta, alpha, 0.6), edge(pb, 4, beta, alpha, 0.9)],
        },
    ]
    publication = {"oci_ref": "registry/x@sha256:0", "published_at": published_at, "run_id": 7}
    content = {"edges": {}, "nodes": {}}
    manifest = [
        {
            "schema": producer.LOWER_SCHEMA,
            "tenant": DOMAIN_ID,
            "withdrawals_emitted": 0,
            "inputs": [
                {
                    "packet_id": packet,
                    "manifest_digest": digest,
                    "publication": {**publication, "run_id": "7"},
                }
                for packet, digest in ((pa, da), (pb, db), (pc, dc))
            ],
        },
        *(
            {
                "batch": i,
                "entity_type": p["entity_type"],
                "rows": len(p["batch"]),
                "sha256": producer.sha256(producer.canonical(p)),
            }
            for i, p in enumerate(payloads)
        ),
        {"content": content, "content_sha256": producer.sha256(producer.canonical(content))},
    ]
    index = [
        {"bundle": f"unit/{digest}", "manifest_digest": digest, "publication": publication}
        for digest in (da, db, dc)
    ]
    return {"batches.jsonl": payloads, "manifest.jsonl": manifest, "publication-index.jsonl": index}


def _write(directory: Path, files: dict[str, list[dict[str, Any]]]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    meta = json.dumps({"_l9_meta": {"l9_schema": 1}})
    for name, records in files.items():
        lines = [meta, *(json.dumps(r, sort_keys=True) for r in records)]
        (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory


def _requests(directory: Path) -> dict[str, dict[str, Any]]:
    built = producer.build_requests(producer.load_evidence(directory))
    return {r["entity"]["repository_id"]: r for r in built}


def _by_field(request: dict[str, Any]) -> dict[str, dict[str, Any]]:
    observed = {o["field"]: o for o in request["observations"]}
    assert len(observed) == len(request["observations"]), "one observation per field"
    return observed


def test_synthetic_run_is_byte_identical_on_replay(tmp_path: Path) -> None:
    first = producer.generated(_write(tmp_path / "one", _synthetic()))
    second = producer.generated(_write(tmp_path / "two", _synthetic()))
    assert first == second
    assert set(first) == {producer.REQUESTS_FILE, producer.RECEIPT_FILE}


def test_every_request_has_the_v2_members_and_a_stable_id(tmp_path: Path) -> None:
    requests = _requests(_write(tmp_path, _synthetic()))
    assert list(requests) == sorted(requests)
    for repository_id, request in requests.items():
        assert request["contract"] == "eie.converge.request/v2"
        assert request["cartridge"] == {"id": DOMAIN_ID, "version": "0.4.0"}
        assert request["node"] == "Repository"
        assert request["entity"] == {"id": repository_id, "repository_id": repository_id}
        assert "name" not in request["entity"]
        assert [t["field"] for t in request["targets"]] == list(producer.TARGETS)


def test_every_observation_states_kind_ref_time_and_confidence(tmp_path: Path) -> None:
    for request in _requests(_write(tmp_path, _synthetic())).values():
        for observation in request["observations"]:
            assert set(observation) == {
                "field",
                "value",
                "source_kind",
                "source_ref",
                "observed_at",
                "confidence",
            }
            assert observation["source_kind"] == "l9.observed.topology"
            assert "packet:" in observation["source_ref"]
            assert "sha256:" in observation["source_ref"]
            assert observation["observed_at"] == SYN_PUBLISHED
            assert isinstance(observation["confidence"], float)
            assert 0.0 < observation["confidence"] <= 1.0
            assert observation["field"] not in COMPUTED


def test_counts_kinds_and_confidence_follow_the_edges(tmp_path: Path) -> None:
    requests = _requests(_write(tmp_path, _synthetic()))
    alpha = _by_field(requests["repo:synthetic/alpha"])
    assert alpha["revision"]["value"] == "git:" + "a" * 40
    assert alpha["revision"]["confidence"] == producer.ROW_CONFIDENCE == 1.0
    assert alpha["revision"]["source_ref"].endswith(f";bundle=sha256:{'a' * 64}")
    assert alpha["provided_capability_count"]["value"] == 2
    assert alpha["provided_capability_kinds"]["value"] == ["command", "http-route"]
    # Weakest of the per-capability best confidences.
    assert alpha["provided_capability_count"]["confidence"] == 0.7
    assert alpha["repository_dependent_count"]["value"] == 1
    # The dependents edges were lowered from beta's packet, so that packet is cited.
    assert (
        f"packets=packet:{'b' * 64}@sha256:{'b' * 64};edges=2"
        in (alpha["repository_dependent_count"]["source_ref"])
    )
    beta = _by_field(requests["repo:synthetic/beta"])
    # Two edges to one repository are one dependency, at the stronger edge's confidence.
    assert beta["repository_dependency_count"]["value"] == 1
    assert beta["repository_dependency_count"]["confidence"] == 0.9


def test_a_repository_with_no_edge_gets_no_count_never_a_zero(tmp_path: Path) -> None:
    requests = _requests(_write(tmp_path, _synthetic()))
    assert set(_by_field(requests["repo:synthetic/gamma"])) == {"revision", "packet_id"}
    assert "repository_dependency_count" not in _by_field(requests["repo:synthetic/alpha"])
    for request in requests.values():
        assert all(o["value"] not in (0, [], None) for o in request["observations"])


@pytest.mark.parametrize("published_at", ["1970-01-01T00:00:00Z", "2026-11-02T03:04:05", "soon"])
def test_an_epoch_naive_or_malformed_publication_time_is_refused(
    tmp_path: Path, published_at: str
) -> None:
    with pytest.raises(producer.EvidenceError, match="published_at"):
        producer.load_evidence(_write(tmp_path, _synthetic(published_at)))


def test_a_batch_that_differs_from_its_manifest_digest_is_refused(tmp_path: Path) -> None:
    files = _synthetic()
    files["batches.jsonl"][0]["batch"][0]["revision"] = "git:" + "f" * 40
    with pytest.raises(producer.EvidenceError, match="does not match the manifest digest"):
        producer.load_evidence(_write(tmp_path, files))


def _rehash(files: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    for payload, stated in zip(files["batches.jsonl"], files["manifest.jsonl"][1:-1], strict=True):
        stated["sha256"] = producer.sha256(producer.canonical(payload))
    return files


@pytest.mark.parametrize(
    ("member", "value", "message"),
    [
        ("assertion_status", "inferred", "not a positive observed assertion"),
        ("polarity", "negative", "not a positive observed assertion"),
        ("confidence", None, "states no confidence"),
        ("from_id", "repo:synthetic/unlisted", "names a repository with no row"),
    ],
)
def test_an_edge_the_cartridge_cannot_express_refuses_the_run(
    tmp_path: Path, member: str, value: Any, message: str
) -> None:
    files = copy.deepcopy(_synthetic())
    files["batches.jsonl"][2]["batch"][0][member] = value
    directory = _write(tmp_path, _rehash(files))
    with pytest.raises(producer.EvidenceError, match=message):
        producer.build_requests(producer.load_evidence(directory))


def test_a_row_time_that_is_not_the_publication_time_is_refused(tmp_path: Path) -> None:
    files = copy.deepcopy(_synthetic())
    files["batches.jsonl"][0]["batch"][0]["observed_at"] = "1970-01-01T00:00:00Z"
    directory = _write(tmp_path, _rehash(files))
    with pytest.raises(producer.EvidenceError, match="observed_at"):
        producer.build_requests(producer.load_evidence(directory))


def test_check_mode_reports_a_stale_output_and_writes_nothing(tmp_path: Path) -> None:
    evidence, out = _write(tmp_path / "in", _synthetic()), tmp_path / "out"
    arguments = ["--evidence", str(evidence), "--out", str(out)]
    assert producer.main([*arguments, "--check"]) == 1
    assert not out.exists()
    assert producer.main(arguments) == 0
    assert producer.main([*arguments, "--check"]) == 0
    (out / producer.REQUESTS_FILE).write_text("{}\n", encoding="utf-8")
    assert producer.main([*arguments, "--check"]) == 1


# ── The committed run of real shape ───────────────────────────────────────────────────


def _real_requests() -> list[dict[str, Any]]:
    text = (SLICE / producer.REQUESTS_FILE).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


REAL = _real_requests()
REAL_IDS = [r["entity"]["repository_id"] for r in REAL]


def test_committed_inputs_are_the_pinned_ceg_fixture() -> None:
    for name, digest in INPUT_SHA256.items():
        assert hashlib.sha256((INPUTS / name).read_bytes()).hexdigest() == digest, name


def test_no_real_run_is_committed_in_this_public_repository() -> None:
    """A real run names files, routes and revisions of private repositories (removed 2026-12-30)."""
    campaign = REPO / "docs/campaigns/l9-domain-operationalization-01-12-26-26"
    assert [p.name for p in campaign.rglob("*") if p.is_file() and p.suffix != ".md"] == []
    fixtures = [p.read_text(encoding="utf-8") for p in SLICE.rglob("*") if p.is_file()]
    assert fixtures
    assert [text for text in fixtures if "quantum-l9" in text.lower()] == []


def test_committed_requests_and_receipt_replay_byte_for_byte() -> None:
    files = producer.generated(INPUTS)
    for name, text in files.items():
        assert (SLICE / name).read_bytes() == text.encode("utf-8"), name
    assert producer.main(["--evidence", str(INPUTS), "--out", str(SLICE), "--check"]) == 0


def test_real_run_covers_every_lowered_repository_once() -> None:
    evidence = producer.load_evidence(INPUTS)
    lowered = sorted(r["repository_id"] for r in evidence.batches["repositories"])
    assert lowered == REAL_IDS
    assert len(REAL_IDS) == len(set(REAL_IDS)) == 14
    assert len(evidence.packets) == 13
    assert all(i.startswith("repo:") and "/" in i for i in REAL_IDS)


def test_real_observations_carry_the_publication_time_never_an_epoch() -> None:
    observations = [o for r in REAL for o in r["observations"]]
    assert len(observations) == 54
    for observation in observations:
        assert observation["observed_at"] == PUBLISHED
        assert datetime.fromisoformat(observation["observed_at"]).year == 2026
        assert observation["source_kind"] == "l9.observed.topology"
        assert isinstance(observation["confidence"], float)
        assert 0.0 < observation["confidence"] <= 1.0
    assert "1970" not in (SLICE / producer.REQUESTS_FILE).read_text(encoding="utf-8")


# ── The real requests through the existing converge v2.1 path ────────────────


class ProviderSeam:
    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, *_args: Any, **_kwargs: Any) -> EnrichResponse:
        self.calls += 1
        return EnrichResponse(state="completed", fields={}, confidence=0.0, tokens_used=0)


async def _converge(payload: dict[str, Any]) -> tuple[dict[str, Any], ProviderSeam, AsyncMock]:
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
        graph_sync = AsyncMock()
        router_factory.return_value.notify_graph_sync = graph_sync
        router_factory.return_value.notify_score_invalidate = AsyncMock()
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock()
        get_side_effect_coordinator().reset_for_tests()
        try:
            result = await handlers.handle_converge(DOMAIN_ID, copy.deepcopy(payload))
        finally:
            get_side_effect_coordinator().reset_for_tests()
    return result, seam, graph_sync


def _walk(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def test_the_flag_is_off_by_default() -> None:
    from app.core.config import Settings

    assert Settings.model_fields[FLAG].default is False


@pytest.mark.parametrize("request_body", REAL, ids=REAL_IDS)
async def test_real_request_converges_on_observations_alone(
    request_body: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), FLAG, True)
    result, seam, graph_sync = await _converge(request_body)

    # No provider or LLM call, and no graph sync awaited by the converge itself.
    assert seam.calls == 0
    assert result["tokens_used"] == 0
    assert result["state"] == "completed"
    assert result["failure_reason"] is None
    assert result["convergence_reason"] == "observation_premises_only"
    graph_sync.assert_not_awaited()
    assert result["resolution"]["cartridge_id"] == DOMAIN_ID
    assert result["resolution"]["node"] == "Repository"

    evidence = result["field_evidence"]
    stated = {o["field"]: o for o in request_body["observations"]}
    assert set(evidence) == set(producer.TARGETS)

    # Qualification: every stated field is observed, with its value and provenance.
    for name, observation in stated.items():
        entry = evidence[name]
        assert entry["state"] == "observed", name
        assert entry["admitted"] is False, name
        assert entry["value"] == observation["value"], name
        assert entry["confidence"] == observation["confidence"], name
        assert entry["conflict"] is None and entry["derivation"] is None, name
        assert "superseded" not in entry and "inadmissible_sources" not in entry, name
        (source,) = entry["sources"]
        assert source["source_type"] == "request_observation"
        assert source["source_ref"] == observation["source_ref"]
        assert source["method"] == observation["source_kind"]
        assert source["observed_at"] == observation["observed_at"]
        assert entry["identity"]["subject_ref"] == request_body["entity"]["id"]

    # Inference: a computed field is inferred exactly when its premises were
    # observed — count >= 1, kind present, a kind pair, or both sides of the
    # dependency cascade. Absence derives nothing and never a false.
    values = {name: obs["value"] for name, obs in stated.items()}
    kinds = set(values.get("provided_capability_kinds") or [])
    expected_derived: set[str] = set()
    for name, (premise, _rule_id, _version) in COMPUTED.items():
        if premise in values and isinstance(values[premise], int) and values[premise] >= 1:
            expected_derived.add(name)
    for name, (kind, _rule_id) in KIND_COMPUTED.items():
        if kind in kinds:
            expected_derived.add(name)
    if len(kinds) >= 2:
        expected_derived.add("has_multi_kind_capability_surface")
    if {"has_observed_dependents", "has_observed_dependencies"} <= expected_derived:
        expected_derived.add("is_dependency_integration_point")

    for name, (premise, rule_id, version) in COMPUTED.items():
        entry = evidence[name]
        if name not in expected_derived:
            assert entry["state"] == "unknown", name
            continue
        assert (entry["state"], entry["value"], entry["admitted"]) == ("inferred", True, True)
        derivation = entry["derivation"]
        assert derivation["method"] == rule_id
        assert derivation["rule_or_model_version"] == version
        assert derivation["inputs"] == [premise]
        assert derivation["input_sources"] == {premise: [stated[premise]["source_ref"]]}
        assert derivation["confidence_basis"] == "stated_premises"
        # Bounded by the weakest premise: never above what the evidence stated.
        assert entry["confidence"] == stated[premise]["confidence"]

    for name, (kind, rule_id) in KIND_COMPUTED.items():
        entry = evidence[name]
        if name not in expected_derived:
            assert entry["state"] == "unknown", name
            continue
        assert (entry["state"], entry["value"], entry["admitted"]) == ("inferred", True, True)
        derivation = entry["derivation"]
        assert derivation["method"] == rule_id
        assert derivation["rule_or_model_version"] == "l9-ops-inference-0.2.0"
        assert derivation["inputs"] == ["provided_capability_kinds"]
        assert derivation["input_sources"] == {
            "provided_capability_kinds": [stated["provided_capability_kinds"]["source_ref"]]
        }
        assert entry["confidence"] == stated["provided_capability_kinds"]["confidence"]

    for name in ("has_multi_kind_capability_surface", "is_dependency_integration_point"):
        entry = evidence[name]
        if name not in expected_derived:
            assert entry["state"] == "unknown", name
        else:
            assert (entry["state"], entry["value"], entry["admitted"]) == (
                "inferred",
                True,
                True,
            ), name

    # Unknown stays unknown: every other field, with a reason, and no invented value.
    derived = expected_derived
    for name in set(producer.TARGETS) - set(stated) - derived:
        entry = evidence[name]
        assert entry["state"] == "unknown", name
        assert entry["unknown_reason"] == "no_evidence", name
        assert "value" not in entry or entry["value"] is None, name
    assert {e["state"] for e in evidence.values()} <= {"observed", "inferred", "unknown"}
    # Only derived values are admitted; an observation never becomes an answer field.
    assert result["fields"] == dict.fromkeys(derived, True)
    assert "1970" not in {str(v)[:4] for v in _walk(evidence) if isinstance(v, str)}


async def test_without_the_flag_the_same_request_still_plans_a_provider_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production default. The $0 result above depends on the flag, and says so."""
    request_body = next(r for r in REAL if len(r["observations"]) > 2)
    monkeypatch.setattr(get_settings(), FLAG, False)
    off, off_seam, _sync = await _converge(request_body)
    monkeypatch.setattr(get_settings(), FLAG, True)
    on, on_seam, _sync = await _converge(request_body)
    assert (off_seam.calls, on_seam.calls) == (1, 0)
    # Observed evidence is the same either way; only the flag makes it a premise.
    for observation in request_body["observations"]:
        name = observation["field"]
        assert off["field_evidence"][name]["state"] == "observed"
        assert off["field_evidence"][name]["value"] == on["field_evidence"][name]["value"]
    for name in ALL_COMPUTED:
        assert off["field_evidence"][name]["state"] == "unknown"


@pytest.mark.parametrize("request_body", REAL, ids=REAL_IDS)
async def test_real_request_graph_row_is_the_two_observed_values_only(
    request_body: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The field set the real converge path builds for CEG, projected onto the declared row.

    `revision` and `packet_id` declare their provenance companion (as CEG's pack
    0.5.0 does), so the observation is eligible and labelled `observed`. The
    counts, the kinds and the computed fields are not row properties: never sent.
    Nothing is sent here: the Gate router is a stub and no CEG is involved.
    """
    from app.engines import handlers
    from app.engines.packet_router import project_graph_sync_row, resolve_graph_sync_contract

    monkeypatch.setattr(get_settings(), FLAG, True)
    spy = AsyncMock(side_effect=handlers.converge_graph_fields)
    with patch("app.engines.handlers.converge_graph_fields", spy):
        result, seam, _sync = await _converge(request_body)
    assert (result["state"], seam.calls) == ("completed", 0)
    (call,) = spy.await_args_list
    labelled = await handlers.converge_graph_fields(**call.kwargs)

    spec = DomainYamlReader(CARTRIDGES).load(DOMAIN_ID).raw_spec
    contract = resolve_graph_sync_contract(dict(spec), node_label="Repository")
    assert contract is not None
    repository_id = request_body["entity"]["repository_id"]
    projection = project_graph_sync_row(entity_id=repository_id, fields=labelled, contract=contract)
    assert projection.defects == ()
    stated = {o["field"]: o["value"] for o in request_body["observations"]}
    assert projection.row == {
        "repository_id": repository_id,
        "revision": stated["revision"],
        "revision_provenance": "observed",
        "packet_id": stated["packet_id"],
        "packet_id_provenance": "observed",
    }
    assert set(projection.row).isdisjoint(set(producer.TARGETS) - {"revision", "packet_id"})


async def test_an_observation_of_another_class_is_refused_as_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`evidence_classes` is enforced by the existing path: only topology evidence counts."""
    request_body = copy.deepcopy(next(r for r in REAL if len(r["observations"]) > 2))
    for observation in request_body["observations"]:
        observation["source_kind"] = "l9.configured.ci"
    monkeypatch.setattr(get_settings(), FLAG, True)
    result, seam, _sync = await _converge(request_body)
    assert seam.calls == 0
    for entry in result["field_evidence"].values():
        assert entry["state"] == "unknown"
    assert result["fields"] == {}


async def test_plasticos_is_untouched_by_the_fixture_root() -> None:
    """The published tenant still loads from `domains/`; the fixture root does not hold it."""
    served = DomainYamlReader(REPO / "domains").list_directory_domains()
    assert served == [DOMAIN_ID, "plasticos"]
    assert "plasticos" not in DomainYamlReader(CARTRIDGES).list_directory_domains()
    assert DomainYamlReader(REPO / "domains").load("plasticos").domain_id == "plasticos"
