"""Lane E2: deterministic specialist-evidence extractor, on synthetic fixtures only.

ACCEPTANCE.md A2, A3, A4, A5, A11, A12 (campaign eie-domain-neutral-dogfood-12-04-26).
The fixture repositories are built into local git repositories under tmp_path; no
real L9 repository is read and no real output is produced here.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
import random
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTRACTOR = ROOT / "docs/campaigns/eie-domain-neutral-dogfood-12-04-26/lanes/E2/extract.py"
FIXTURES = ROOT / "tests/fixtures/l9_dogfood_extract"
REPOS = {
    "synthetic/alpha": "alpha",
    "synthetic/beta": "beta",
    "synthetic/topology": "topology",
}

pytestmark = pytest.mark.unit


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("l9_dogfood_extract", EXTRACTOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ex = _load()


def _git(repo: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(repo),
        "PATH": "/usr/bin:/bin:/usr/local/bin",
    }
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, env=env, check=True, text=True
    )
    return out.stdout.strip()


def _commit_tree(repo: Path) -> str:
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fixture")
    return _git(repo, "rev-parse", "HEAD")


class Built:
    def __init__(self, clones: dict[str, Path], manifest: dict[str, Any]):
        self.clones = clones
        self.manifest = manifest


@pytest.fixture
def built(tmp_path: Path) -> Built:
    clones: dict[str, Path] = {}
    revs: dict[str, str] = {}
    for name, folder in REPOS.items():
        repo = tmp_path / "clones" / folder
        shutil.copytree(FIXTURES / "repos" / folder, repo)
        revs[name] = _commit_tree(repo)
        clones[name] = repo
    # The frozen run record names frozen revisions, so it is built after them.
    records = tmp_path / "clones" / "records"
    records.mkdir()
    record = (FIXTURES / "records/run.template.json").read_text("utf-8")
    for name, rev in revs.items():
        record = record.replace(f"@REV:{name}@", rev)
    (records / "run.json").write_text(record, "utf-8")
    revs["synthetic/records"] = _commit_tree(records)
    clones["synthetic/records"] = records

    text = (FIXTURES / "manifest.template.json").read_text("utf-8")
    for name, rev in revs.items():
        text = text.replace(f"@REV:{name}@", rev)
    text = text.replace(
        "@SHA256:synthetic/records:run.json@",
        hashlib.sha256(record.encode("utf-8")).hexdigest(),
    )
    return Built(clones, json.loads(text))


def _observations(files: dict[str, str]) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for name, body in sorted(files.items())
        if name.endswith(ex.OUTPUT_SUFFIX)
        for line in body.splitlines()
    ]


def _entry(manifest: dict[str, Any], kind: str) -> dict[str, Any]:
    return next(s for s in manifest["sources"] if s["source_kind"] == kind)


# ------------------------------------------------------------------- A2


def test_a2_two_runs_are_byte_identical_and_sums_match(built: Built, tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(built.manifest), "utf-8")
    clone_args = [arg for n, p in built.clones.items() for arg in ("--clone", f"{n}={p}")]
    outs = [tmp_path / "run1", tmp_path / "run2"]
    for out in outs:
        argv = ["extract", "--manifest", str(manifest_path), *clone_args, "--out", str(out)]
        assert ex.main(argv) == 0

    first = {p.name: p.read_bytes() for p in outs[0].iterdir()}
    second = {p.name: p.read_bytes() for p in outs[1].iterdir()}
    assert first == second
    assert set(first) == {
        "alpha-beta.observations.jsonl",
        "beta-gamma.observations.jsonl",
        "SHA256SUMS",
    }
    expected_sums = "".join(
        f"{hashlib.sha256(first[name]).hexdigest()}  {name}\n"
        for name in sorted(first)
        if name != "SHA256SUMS"
    )
    assert first["SHA256SUMS"].decode("utf-8") == expected_sums


def test_a2_output_is_independent_of_manifest_order(built: Built) -> None:
    baseline = ex.extract(built.manifest, built.clones)
    shuffled = copy.deepcopy(built.manifest)
    random.Random(7).shuffle(shuffled["sources"])
    assert ex.extract(shuffled, built.clones) == baseline


def test_a2_output_is_canonical_sorted_jsonl(built: Built) -> None:
    files = ex.extract(built.manifest, built.clones)
    for name, body in files.items():
        if name == "SHA256SUMS":
            continue
        lines = body.splitlines(keepends=True)
        assert lines == sorted(lines)
        for line in lines:
            assert ex.canonical_line(json.loads(line)) == line


def test_a2_working_tree_drift_does_not_change_output(built: Built) -> None:
    baseline = ex.extract(built.manifest, built.clones)
    alpha = built.clones["synthetic/alpha"]
    (alpha / "contracts/dependencies.yaml").write_text("drifted: true\n", "utf-8")
    _git(alpha, "commit", "-q", "-am", "later commit")
    assert ex.extract(built.manifest, built.clones) == baseline


# ------------------------------------------------------------------- A3


def test_a3_every_source_ref_resolves_to_its_cited_lines(built: Built, tmp_path: Path) -> None:
    files = ex.extract(built.manifest, built.clones)
    ex.write_output(files, tmp_path / "out")
    observations = _observations(files)
    assert ex.verify_output(tmp_path / "out", built.clones) == len(observations) == 6
    for observation in observations:
        ref = ex.parse_source_ref(observation["source_ref"])
        assert ref.render() == observation["source_ref"]
        cited = ex.resolve(ref, built.clones)
        assert hashlib.sha256(cited).hexdigest() == ref.sha256
        assert ref.revision == built.manifest["repositories"][ref.repo]
        # The value is stated by the cited bytes, never computed.
        assert observation["value"] in cited.decode("utf-8")


def test_a3_cited_bytes_are_the_exact_lines(built: Built) -> None:
    files = ex.extract(built.manifest, built.clones)
    declared = next(o for o in _observations(files) if o["source_kind"] == "l9.declared.contract")
    ref = ex.parse_source_ref(declared["source_ref"])
    assert (ref.start, ref.end) == (4, 5)
    lines = (FIXTURES / "repos/alpha/contracts/dependencies.yaml").read_bytes().splitlines(True)
    assert ex.resolve(ref, built.clones) == b"".join(lines[3:5])
    assert declared["value"] == "v1.4.0"


def test_a3_a_tampered_reference_does_not_resolve(built: Built) -> None:
    observation = _observations(ex.extract(built.manifest, built.clones))[0]
    ref = ex.parse_source_ref(observation["source_ref"])
    for bad in (
        ex.SourceRef(ref.repo, ref.revision, ref.path, ref.start, ref.end, "0" * 64, ref.extras),
        ex.SourceRef(ref.repo, ref.revision, ref.path, ref.start, ref.end + 1, ref.sha256),
        ex.SourceRef(ref.repo, "f" * 40, ref.path, ref.start, ref.end, ref.sha256),
    ):
        with pytest.raises(ex.ExtractionError):
            ex.resolve(bad, built.clones)


def test_a3_verify_detects_an_edited_output(built: Built, tmp_path: Path) -> None:
    out = tmp_path / "out"
    ex.write_output(ex.extract(built.manifest, built.clones), out)
    target = out / "beta-gamma.observations.jsonl"
    target.write_bytes(target.read_bytes().replace(b"v0.9.2", b"v0.9.3"))
    with pytest.raises(ex.ExtractionError, match="SHA256SUMS mismatch"):
        ex.verify_output(out, built.clones)


# ------------------------------------------------------------------- A4


def test_a4_extraction_opens_no_socket(built: Built, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network transport attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    before = set(sys.modules)
    ex.extract(built.manifest, built.clones)
    loaded = set(sys.modules) - before
    transports = ("httpx", "requests", "aiohttp", "urllib3", "http.client", "app.services")
    assert not [m for m in loaded if m.startswith(transports)]


def test_a4_extractor_imports_no_transport_provider_or_app_module() -> None:
    tree = ast.parse(EXTRACTOR.read_text("utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    forbidden = ("socket", "http", "urllib", "httpx", "requests", "aiohttp", "ssl", "app")
    assert not [m for m in imported if m.split(".")[0] in forbidden]
    # Without any app import the extractor cannot reach the provider catalog or a
    # spend ledger: its spend is zero by construction.
    assert "subprocess" in imported  # local `git cat-file` only; see the next test


def test_a4_git_is_invoked_without_remote_protocols(
    built: Built, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []
    real = subprocess.run

    def spy(argv: list[str], **kwargs: Any) -> Any:
        calls.append(argv)
        assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
        return real(argv, **kwargs)

    monkeypatch.setattr(ex.subprocess, "run", spy)
    ex.extract(built.manifest, built.clones)
    assert calls
    for argv in calls:
        assert argv[:3] == ["git", "-c", "protocol.allow=never"]
        assert argv[5] == "cat-file"


# ------------------------------------------------------- v2.1 shape (C5)


def test_c5_every_line_is_a_request_v21_observation(built: Built) -> None:
    from app.engines.converge_request_v2 import _observations as v21_observations

    observations = _observations(ex.extract(built.manifest, built.clones))
    for observation in observations:
        assert set(observation) == ex.OBSERVATION_KEYS
    accepted = v21_observations(observations, set(ex.FIELDS), "RepositoryDependency")
    assert list(accepted) == observations


# ------------------------------------------------------------------- A5


def test_a5_one_observation_per_source_and_no_confidence(built: Built) -> None:
    observations = _observations(ex.extract(built.manifest, built.clones))
    assert len(observations) == len(built.manifest["sources"])
    assert all("confidence" not in o for o in observations)
    same = [o for o in observations if o["field"] == "declared_ref" and o["value"] == "v1.4.0"]
    # The same value in two sources stays two observations with two distinct refs;
    # combining them is EIE qualification's job, not the extractor's.
    assert len(same) == 2
    assert len({o["source_ref"] for o in same}) == 2


def test_a5_a_source_cited_twice_is_refused(built: Built) -> None:
    manifest = copy.deepcopy(built.manifest)
    manifest["sources"].append(copy.deepcopy(manifest["sources"][0]))
    with pytest.raises(ex.ExtractionError, match="duplicate citation"):
        ex.extract(manifest, built.clones)


# ------------------------------------------------------------------ A11


def test_a11_output_holds_only_source_stated_fields(built: Built) -> None:
    files = ex.extract(built.manifest, built.clones)
    for observation in _observations(files):
        assert set(observation) == {"field", "value", "source_kind", "source_ref"}
        assert observation["field"] in ex.FIELDS
    assert "dependency_status" not in ex.FIELDS


def test_a11_unknown_or_inferred_field_is_refused(built: Built) -> None:
    for field in ("dependency_status", "anything_else"):
        manifest = copy.deepcopy(built.manifest)
        manifest["sources"][0]["field"] = field
        with pytest.raises(ex.ExtractionError, match="not in the field table"):
            ex.extract(manifest, built.clones)


def test_a11_extractor_and_fixtures_carry_no_conclusions() -> None:
    conclusion_tokens = re.compile(
        r"dependency_status|stale|staleness|conflicting|verdict|satisfied|violated|"
        r"\bcurrent\b|\babsent\b|\bunknown\b|expected_",
        re.IGNORECASE,
    )
    paths = [EXTRACTOR, *sorted(p for p in FIXTURES.rglob("*") if p.is_file())]
    hits = []
    for path in paths:
        for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            # The extractor's own docstring names what it never does; code must not.
            if path == EXTRACTOR and (line.lstrip().startswith("#") or _in_docstring(number)):
                continue
            if conclusion_tokens.search(line):
                hits.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert hits == []


def _in_docstring(number: int) -> bool:
    tree = ast.parse(EXTRACTOR.read_text("utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            and node.lineno <= number <= (node.end_lineno or node.lineno)
        ):
            return True
    return False


# ------------------------------------------------------------------ A12


def test_a12_executed_ci_carries_a_complete_frozen_run_record(built: Built) -> None:
    observations = _observations(ex.extract(built.manifest, built.clones))
    executed = [o for o in observations if o["source_kind"] == "l9.executed.ci"]
    assert len(executed) == 1
    ref = ex.parse_source_ref(executed[0]["source_ref"])
    extras = dict(ref.extras)
    # head_sha is the frozen revision of the repository whose workflow ran (A12).
    alpha = built.manifest["repositories"]["synthetic/alpha"]
    assert extras == {"run_id": "424242", "conclusion": "success", "head_sha": alpha}
    beta = built.manifest["repositories"]["synthetic/beta"]
    assert executed[0]["value"] == beta  # the provider revision the run executed against
    declared = _entry(built.manifest, "l9.executed.ci")["run_record"]["sha256"]
    assert ref.sha256 == declared  # the record is cited whole
    configured = [o for o in observations if o["source_kind"] == "l9.configured.ci"]
    assert all(ex.parse_source_ref(o["source_ref"]).extras == () for o in configured)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda e: e.pop("run_record"), "run_record is required"),
        (lambda e: e["run_record"].update(sha256="0" * 64), "sha256 does not match"),
        (lambda e: e["run_record"].update(workflow_repo="synthetic/beta"), "repository is not"),
        (lambda e: e["run_record"].pop("workflow_repo"), "workflow_repo"),
        (lambda e: e.update(lines=[1, 5]), "cited whole"),
    ],
)
def test_a12_incomplete_run_record_is_refused(built: Built, mutation: Any, message: str) -> None:
    manifest = copy.deepcopy(built.manifest)
    mutation(_entry(manifest, "l9.executed.ci"))
    with pytest.raises(ex.ExtractionError, match=message):
        ex.extract(manifest, built.clones)


@pytest.mark.parametrize(
    ("record", "message"),
    [
        ({"conclusion": "failure", "run_id": 1}, "conclusion is not 'success'"),
        ({"conclusion": "success"}, "no run_id"),
        ({"conclusion": "success", "run_id": 1, "head_sha": "a" * 40}, "head_sha is not"),
        (
            {"conclusion": "success", "run_id": 1, "repository": "synthetic/beta"},
            "repository is not",
        ),
    ],
)
def test_a12_unsuccessful_or_partial_records_are_refused(
    built: Built, record: dict[str, Any], message: str
) -> None:
    records = built.clones["synthetic/records"]
    body = dict(record)
    body.setdefault("repository", "synthetic/alpha")
    body.setdefault("head_sha", built.manifest["repositories"]["synthetic/alpha"])
    text = json.dumps(body, sort_keys=True, indent=2) + "\n"
    (records / "run.json").write_text(text, "utf-8")
    _git(records, "commit", "-q", "-am", "replace record")
    manifest = copy.deepcopy(built.manifest)
    manifest["repositories"]["synthetic/records"] = _git(records, "rev-parse", "HEAD")
    entry = _entry(manifest, "l9.executed.ci")
    entry["lines"] = [1, len(text.splitlines())]
    entry["run_record"]["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    entry["value"] = {"regex": '"conclusion": "([a-z]+)"'}
    with pytest.raises(ex.ExtractionError, match=message):
        ex.extract(manifest, built.clones)


def test_a12_configuration_cannot_claim_execution(built: Built) -> None:
    manifest = copy.deepcopy(built.manifest)
    configured = _entry(manifest, "l9.configured.ci")
    configured["run_record"] = copy.deepcopy(_entry(manifest, "l9.executed.ci")["run_record"])
    with pytest.raises(ex.ExtractionError, match="only for, l9.executed.ci"):
        ex.extract(manifest, built.clones)


# ------------------------------------------------------- refusals (C1)


def test_runtime_class_is_never_emitted(built: Built) -> None:
    manifest = copy.deepcopy(built.manifest)
    manifest["sources"][0]["source_kind"] = "l9.demonstrated.runtime"
    with pytest.raises(ex.ExtractionError, match="no offline witness"):
        ex.extract(manifest, built.clones)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda e: e.update(value={"regex": "(v)([0-9.]+)"}), "exactly one group"),
        (lambda e: e.update(value={"regex": "(nothing-here)"}), "matched 0 times"),
        (lambda e: e.update(lines=[4, 99]), "outside"),
        (lambda e: e.update(path="../escape.yaml"), "not citable"),
        (lambda e: e.update(repo="synthetic/unpinned"), "not pinned"),
        (lambda e: e.update(source_kind="l9.invented"), "unrecognized source_kind"),
        (lambda e: e.update(confidence=0.9), "unrecognized keys"),
    ],
)
def test_manifest_entries_that_state_nothing_are_refused(
    built: Built, mutation: Any, message: str
) -> None:
    manifest = copy.deepcopy(built.manifest)
    mutation(_entry(manifest, "l9.declared.contract"))
    with pytest.raises(ex.ExtractionError, match=message):
        ex.extract(manifest, built.clones)


def test_topology_record_id_must_appear_in_the_cited_bytes(built: Built) -> None:
    manifest = copy.deepcopy(built.manifest)
    _entry(manifest, "l9.observed.topology")["record_id"] = "rec-9999"
    with pytest.raises(ex.ExtractionError, match="record_id does not name"):
        ex.extract(manifest, built.clones)


@pytest.mark.parametrize(
    ("cited", "record_id", "named"),
    [
        (b"id: rec-0001\n", "rec-0001", True),
        (b"id: rec-00012\n", "rec-0001", False),
        (b"id: xrec-0001\n", "rec-0001", False),
        (b"ids: rec-0001 rec-0001\n", "rec-0001", False),
        (b'{"record_id":"rec-0001"}\n{"record_id":"rec-0002"}\n', "rec-0002", True),
        (b'{"record_id":"rec-0001","note":"rec-0002"}\n', "rec-0002", False),
    ],
)
def test_record_id_must_name_one_whole_record(cited: bytes, record_id: str, named: bool) -> None:
    if named:
        ex._check_record_id(record_id, cited, "t")
    else:
        with pytest.raises(ex.ExtractionError, match="record_id"):
            ex._check_record_id(record_id, cited, "t")


def test_a5_disjoint_spans_of_one_blob_are_two_sources(built: Built) -> None:
    manifest = copy.deepcopy(built.manifest)
    twin = copy.deepcopy(_entry(manifest, "l9.declared.contract"))
    twin["lines"] = [6, 7]  # gamma's declaration: a different, disjoint statement
    manifest["sources"].append(twin)
    refs = [
        o["source_ref"]
        for o in _observations(ex.extract(manifest, built.clones))
        if o["source_kind"] == "l9.declared.contract"
    ]
    assert len(refs) == 2


def test_value_is_one_ref_token_never_a_source_line(built: Built) -> None:
    manifest = copy.deepcopy(built.manifest)
    _entry(manifest, "l9.implemented.code")["value"] = {"text": True}
    with pytest.raises(ex.ExtractionError, match="value must be"):
        ex.extract(manifest, built.clones)
    _entry(manifest, "l9.implemented.code")["value"] = {"regex": "^(from .*)$"}
    with pytest.raises(ex.ExtractionError, match="single ref token"):
        ex.extract(manifest, built.clones)


def test_cli_reports_refusal_and_writes_nothing(built: Built, tmp_path: Path) -> None:
    manifest = copy.deepcopy(built.manifest)
    manifest["sources"][0]["field"] = "dependency_status"
    path = tmp_path / "m.json"
    path.write_text(json.dumps(manifest), "utf-8")
    out = tmp_path / "out"
    clone_args = [arg for n, p in built.clones.items() for arg in ("--clone", f"{n}={p}")]
    assert ex.main(["extract", "--manifest", str(path), *clone_args, "--out", str(out)]) == 1
    assert not out.exists()


def test_extract_refuses_a_nonempty_output_directory(built: Built, tmp_path: Path) -> None:
    out = tmp_path / "out"
    ex.write_output(ex.extract(built.manifest, built.clones), out)
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    # A rerun with a subject removed must not leave the old subject's file behind.
    manifest = copy.deepcopy(built.manifest)
    manifest["sources"] = [s for s in manifest["sources"] if s["subject"] != "beta-gamma"]
    with pytest.raises(ex.ExtractionError, match="new or empty"):
        ex.write_output(ex.extract(manifest, built.clones), out)
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert ex.verify_output(out, built.clones) == 6


# ==============================================================================
# AUDITOR BLOCK — independent audit of PR #553 at 8812ad37 (campaign eie-dn-dogfood).
# Findings delivered as failing tests (operating_protocol one_pr_per_lane). The builder
# repairs the extractor or its fixtures and never edits this block. Everything above
# this marker is the builder's file, byte-identical to 8812ad37.
# ==============================================================================


def _without_configured_ci(manifest: dict[str, Any]) -> dict[str, Any]:
    """The manifest minus the configured-CI entry, so each finding below is isolated
    from the C3 finding and fails only for its own reason."""
    manifest = copy.deepcopy(manifest)
    manifest["sources"] = [s for s in manifest["sources"] if s["source_kind"] != "l9.configured.ci"]
    return manifest


# ---------------------------------------------------------------- C3 / A12


def test_audit_c3_configured_ci_never_states_the_ci_witness_field(built: Built) -> None:
    """C3: CI configuration is never execution evidence.

    `ci_witness_revision` is "the provider revision a completed, successful CI run
    on the consumer revision executed against" (E1 spec.yaml, MAPPING.md: "CI
    configuration (`l9.configured.ci`) is never its evidence"). An observation
    `{field: ci_witness_revision, source_kind: l9.configured.ci}` puts a configured
    pin into the execution-witness field, so the extractor must refuse it. The
    fixture manifest currently emits exactly that observation. Either a refusal or
    a corrected manifest satisfies this test; the next test pins the refusal.
    """
    try:
        files = ex.extract(built.manifest, built.clones)
    except ex.ExtractionError:
        return
    misfiled = [
        o["source_ref"]
        for o in _observations(files)
        if o["field"] == "ci_witness_revision" and o["source_kind"] != "l9.executed.ci"
    ]
    assert misfiled == []


def test_audit_c3_extractor_refuses_ci_witness_from_any_non_executed_class(built: Built) -> None:
    """Same rule, independent of the fixture manifest: only `l9.executed.ci` states it."""
    for kind in ("l9.declared.contract", "l9.implemented.code", "l9.configured.ci"):
        manifest = _without_configured_ci(built.manifest)
        entry = _entry(manifest, "l9.declared.contract")
        entry["field"] = "ci_witness_revision"
        entry["source_kind"] = kind
        with pytest.raises(ex.ExtractionError):
            ex.extract(manifest, built.clones)


# ------------------------------------------------------------------- A7


def test_audit_a7_runtime_witness_is_never_stated_by_another_class(built: Built) -> None:
    """A7 / C1: runtime has no offline witness, so `runtime_witness` is never emitted.

    `l9.demonstrated.runtime` is refused, but the field table still lets any other
    class (a contract, code, CI configuration) state `runtime_witness`, which would
    turn a declaration into a runtime witness instead of leaving the class `unknown`.
    """
    manifest = _without_configured_ci(built.manifest)
    _entry(manifest, "l9.declared.contract")["field"] = "runtime_witness"
    with pytest.raises(ex.ExtractionError):
        ex.extract(manifest, built.clones)


# ------------------------------------------------------- topology record_id


def test_audit_topology_record_id_must_be_a_whole_record_id(built: Built) -> None:
    """A3: `record_id` is checked as a substring of the cited bytes.

    `rec-000` is a prefix of `rec-0001`, and `0001` is a suffix of it: neither names
    the cited record, yet both pass the `in cited` check and land in the source_ref
    as `record_id=...`, citing a record that does not exist.
    """
    for wrong in ("rec-000", "0001", "rec"):
        manifest = _without_configured_ci(built.manifest)
        _entry(manifest, "l9.observed.topology")["record_id"] = wrong
        with pytest.raises(ex.ExtractionError, match="record_id"):
            ex.extract(manifest, built.clones)


# ------------------------------------------------------------------- A5


def test_audit_a5_one_source_cannot_count_twice_through_an_overlapping_span(
    built: Built,
) -> None:
    """A5: "one source cannot count as two" (E2 README).

    Duplicate detection keys on the rendered source_ref, so citing the same blob
    at the same revision for the same subject and field with an overlapping line
    span (L4-L5 and L5-L5 both state `v1.4.0`) yields two observations from one
    source, inflating the source count EIE qualification sees.
    """
    manifest = _without_configured_ci(built.manifest)
    twin = copy.deepcopy(_entry(manifest, "l9.declared.contract"))
    twin["lines"] = [5, 5]
    manifest["sources"].append(twin)
    with pytest.raises(ex.ExtractionError):
        ex.extract(manifest, built.clones)


# --------------------------------------------------------------- C1 / A11


_REF_TOKEN = re.compile(r"^\S+$")


def test_audit_c1_ref_fields_hold_the_stated_ref_not_a_source_line(built: Built) -> None:
    """C1 / A11: an observation's value is the value the source states for the field.

    `implemented_ref` is "the provider revision the consumer's code pins". The
    fixture's `{"text": true}` entry emits the whole import line
    (`from ... import GammaClient  # pinned: v0.9.2`) as the ref, which no source
    states as a ref and which can never agree with a declared ref.
    """
    observations = _observations(ex.extract(_without_configured_ci(built.manifest), built.clones))
    bad = [
        (o["field"], o["value"])
        for o in observations
        if o["field"] in ex.FIELDS and not _REF_TOKEN.match(o["value"])
    ]
    assert bad == []
