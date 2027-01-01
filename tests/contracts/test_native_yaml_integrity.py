"""Raw native YAML ambiguity must fail before admission or cached reuse.

L9_META:
  tier: 2
  domain: enrichment
  authority: native-domain-remediation-F-003
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml

from app.engines.domain_yaml_reader import DomainPublicationError, DomainYamlReader
from tests.contracts.ceg_revision import CEG_REVISION, CEG_SPECIMEN
from tests.contracts.plasticos_unserved import SPEC_0_6_6

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]
GOOD = SPEC_0_6_6.read_bytes()
# The specimen's own version line, whatever revision it is at: the anchor must
# not go stale each time the cartridge version is bumped.
VERSION_LINE = next(line for line in GOOD.splitlines() if line.startswith(b"version: "))
SPEC_VERSION = VERSION_LINE.split(b'"')[1].decode()
DUPLICATES = {
    "name": GOOD.replace(b"name: plasticos", b"name: other\nname: plasticos", 1),
    "version": GOOD.replace(VERSION_LINE, b'version: "9.0.0"\n' + VERSION_LINE, 1),
    "sync": GOOD.replace(b"sync:\n", b"sync: {}\nsync:\n", 1),
    "properties": GOOD.replace(b"    properties:\n", b"    properties: []\n    properties:\n", 1),
    "type": GOOD.replace(
        b"name: facility_id, type: string",
        b"name: facility_id, type: float, type: string",
        1,
    ),
    "condition": GOOD.replace(b"operator: CONTAINS", b"operator: LT, operator: CONTAINS", 1),
}
# Every variant must really inject its duplicate: an anchor that no longer
# matches the specimen would make the variant the valid spec itself.
assert all(variant != GOOD for variant in DUPLICATES.values())


def _parse(content: bytes | str):
    from app.engines.native_yaml import parse_native_yaml

    return parse_native_yaml(content)


def _publish(root: Path, content: bytes) -> Path:
    """Write only temporary test evidence, never an operator approval."""
    digest = hashlib.sha256(content).hexdigest()
    revision = root / "plasticos/revisions" / digest
    revision.mkdir(parents=True, exist_ok=True)
    (revision / "spec.yaml").write_bytes(content)
    receipt = {
        "schema": "eie.domain-approval/v1",
        "tenant_id": "plasticos",
        "version": SPEC_VERSION,
        "sha256": digest,
        "reviewed_input_sha256": digest,
        "reviewed_by": "test-only-reviewer",
        "approval_ref": "test-only-approval",
        "reviewed_at": "2026-01-01T00:00:00Z",
        "previous_sha256": None,
        "approval_batches": [],
    }
    (revision / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    (root / "plasticos/current.json").write_text(
        json.dumps({"schema": "eie.domain-current/v1", "sha256": digest}), encoding="utf-8"
    )
    return revision


@pytest.mark.parametrize("content", DUPLICATES.values(), ids=DUPLICATES)
def test_parser_rejects_explicit_duplicate_at_every_native_depth(content: bytes) -> None:
    with pytest.raises(yaml.YAMLError, match="[Dd]uplicate"):
        _parse(content)


@pytest.mark.parametrize("content", DUPLICATES.values(), ids=DUPLICATES)
@pytest.mark.parametrize("published", [False, True])
def test_reader_refuses_duplicate_without_cache_or_legacy_fallback(
    tmp_path: Path, content: bytes, published: bool
) -> None:
    if published:
        _publish(tmp_path, GOOD)
        (tmp_path / "plasticos/spec.yaml").write_bytes(GOOD)
    else:
        (tmp_path / "plasticos.yaml").write_bytes(GOOD)
    reader = DomainYamlReader(tmp_path)
    assert reader.load("plasticos").version == SPEC_VERSION
    if published:
        # Hash and receipt correctly bind the ambiguous bytes: hashing is not parsing.
        _publish(tmp_path, content)
        error = DomainPublicationError
    else:
        (tmp_path / "plasticos.yaml").write_bytes(content)
        error = yaml.YAMLError
    for _ in range(2):
        with pytest.raises(error, match="[Dd]uplicate"):
            reader.load("plasticos")


def test_canonical_good_preserves_exact_digest_and_receipt_tamper_refusal(tmp_path: Path) -> None:
    original = bytes(GOOD)
    assert _parse(GOOD) == yaml.safe_load(GOOD)
    assert original == GOOD
    revision = _publish(tmp_path, GOOD)
    reader = DomainYamlReader(tmp_path, require_published=True)
    assert reader.load("plasticos").source_sha256 == hashlib.sha256(GOOD).hexdigest()
    receipt = json.loads((revision / "receipt.json").read_bytes())
    receipt["reviewed_input_sha256"] = "a" * 64
    (revision / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    for _ in range(2):
        with pytest.raises(DomainPublicationError, match="exact published bytes"):
            reader.load("plasticos")


@pytest.mark.parametrize(
    "content",
    [
        "1: value",
        "true: value",
        "null: value",
        "[a, b]: value",
        "{a: b}: value",
        "a: {1: value}",
        "a: &a [*a]",
        "a: &a {self: *a}",
        "a: &a {<<: *a}",
        "a: &a {x: 1}\nb: {<<: [*a]}",
        "a: &a {x: 1}\nb: {<<: *a, <<: *a}",
        "a: &a {x: 1, x: 2}\nb: {<<: *a}",
        "a: &a {x: 1}\nb: {<<: *a, x: 2, x: 3}",
        "a: {<<: 42}",
        "? !!merge {not: string}\n: {x: value}",
        "!!merge other: {x: value}",
        "!!python/object/apply:os.system ['false']",
        "a: 1\n---\nb: 2",
    ],
)
def test_nonstring_cycle_merge_and_unsafe_tag_negatives(content: str) -> None:
    with pytest.raises(yaml.YAMLError):
        _parse(content)


def test_single_merge_allows_explicit_override_in_either_order() -> None:
    for body in ("<<: *base, x: override", "x: override, <<: *base"):
        assert _parse(f"base: &base {{x: original, y: kept}}\nchild: {{{body}}}")["child"] == {
            "x": "override",
            "y": "kept",
        }
    assert _parse('"<<": literal')["<<"] == "literal"
    assert _parse("a: &a [one, two]\nb: *a")["b"] == ["one", "two"]
    assert _parse("a: &a {x: one}\nb: &b {<<: *a, y: two}\nc: {<<: *b, x: three}")["c"] == {
        "x": "three",
        "y": "two",
    }


@pytest.mark.parametrize(
    "kind", ["depth", "alias-depth", "alias-count", "expansion", "nodes", "bytes"]
)
def test_bounded_resource_negatives(kind: str) -> None:
    if kind == "depth":
        content = "a: " + "[" * 70 + "0" + "]" * 70
    elif kind == "alias-depth":
        lines = ["a0: &a0 one"]
        lines.extend(f"a{i}: &a{i} [*a{i - 1}]" for i in range(1, 65))
        content = "\n".join(lines)
    elif kind == "alias-count":
        content = "a: &a [one]\nb: [" + ",".join(["*a"] * 129) + "]"
    elif kind == "expansion":
        lines = ["a0: &a0 [one, two]"]
        lines.extend(f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 20))
        content = "\n".join(lines)
    elif kind == "nodes":
        content = "a: [" + ",".join(["x"] * 50001) + "]"
    else:
        content = "#" + "x" * (2 * 1024 * 1024)
    with pytest.raises(yaml.YAMLError, match="[Ll]imit|[Bb]ound|[Dd]epth|[Ee]xpansion"):
        _parse(content)


@pytest.mark.parametrize("loader", ["domain", "convergence", "rules"])
def test_retained_legacy_loaders_refuse_recursive_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, loader: str
) -> None:
    from app.engines.convergence.convergence_config import ConvergenceConfig
    from app.engines.inference.rule_loader import load_rules
    from app.services.domain_yaml_reader import DomainSpec

    monkeypatch.chdir(tmp_path)
    path = tmp_path / "config/domains/plasticos.yaml"
    path.parent.mkdir(parents=True)
    path.write_bytes(DUPLICATES["condition"])
    with pytest.raises(yaml.YAMLError, match="[Dd]uplicate"):
        if loader == "domain":
            DomainSpec.from_yaml(path)
        elif loader == "convergence":
            ConvergenceConfig.from_domain_yaml("plasticos")
        else:
            load_rules(path)


def test_pair_duplicate_refused_before_ceg_subprocess(tmp_path: Path, monkeypatch) -> None:
    from scripts import check_domain_compatibility as pair

    eie = tmp_path / "eie.yaml"
    ceg = tmp_path / "ceg.yaml"
    eie.write_bytes(DUPLICATES["sync"])
    ceg.write_bytes(b"domain: {id: plasticos, version: 1.0.0}\n")
    args = argparse.Namespace(eie_spec=eie, ceg_spec=ceg, eie_receipt=None, ceg_receipt=None)

    def forbidden(*_args, **_kwargs):
        pytest.fail("Ambiguous EIE input must be refused before subprocess invocation")

    monkeypatch.setattr(pair.subprocess, "run", forbidden)
    with pytest.raises(yaml.YAMLError, match="[Dd]uplicate"):
        pair.check_pair(args)


@pytest.fixture
def ceg_native_subject() -> tuple[Path, Path, bytes]:
    """Require the real pinned subject explicitly; never find or skip a sibling."""
    repo = Path(os.environ.get("L9_CEG_NATIVE_REPO", ROOT / ".ci-subjects/ceg")).resolve()
    python = Path(os.environ.get("L9_CEG_NATIVE_PYTHON", sys.executable)).absolute()
    if not repo.is_dir():
        pytest.skip("Pinned CEG subject is provisioned by the hosted native jobs")
    revision = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert revision.stdout.strip() == CEG_REVISION
    for relative in (CEG_SPECIMEN, "tools/validate_domain.py"):
        original = subprocess.run(
            ["git", "-C", str(repo), "show", f"{CEG_REVISION}:{relative}"],
            capture_output=True,
            check=True,
            timeout=10,
        ).stdout
        assert (repo / relative).read_bytes() == original
    return repo, python, (repo / CEG_SPECIMEN).read_bytes()


@pytest.mark.parametrize(
    ("workflow_name", "job_name"),
    [
        ("ci.yml", "test"),
        ("pr-pipeline.yml", "l9"),
        ("pr-pipeline.yml", "core-parity"),
        ("l9-contract-control.yml", "select-and-run-gates"),
    ],
)
def test_hosted_native_jobs_provision_pinned_real_ceg_subject(workflow_name, job_name) -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows" / workflow_name).read_text())
    steps = workflow["jobs"][job_name]["steps"]
    checkouts = [
        step
        for step in steps
        if step.get("with", {}).get("repository") == "Quantum-L9/Cognitive.Engine.Graphs"
    ]
    assert len(checkouts) == 1
    checkout = checkouts[0]
    if workflow_name == "l9-contract-control.yml":
        # Core's trusted-checkout: refuses a revision that is not on CEG's main,
        # and never leaves a credential in the checkout (alert #1755).
        action, _, revision = checkout["uses"].partition("@")
        assert action == "Quantum-L9/l9-ci-core/.github/actions/trusted-checkout"
        assert re.fullmatch(r"[0-9a-f]{40}", revision)
    else:
        # actions/checkout v7.0.1, pinned by commit SHA (the tag is the trailing
        # comment in the workflow).
        assert checkout["uses"] == "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
        assert checkout["with"]["persist-credentials"] is False
    assert checkout["with"]["ref"] == "${{ steps.ceg_pin.outputs.sha }}"
    pin = next(step for step in steps if step.get("id") == "ceg_pin")
    assert steps.index(pin) < steps.index(checkout)
    assert "tests/contracts/ceg_revision.py" in pin["run"]
    assert checkout["with"]["path"] == ".ci-subjects/ceg"
    preparation = next(step for step in steps if step.get("name") == "Prepare native CEG validator")
    assert steps.index(checkout) < steps.index(preparation)
    run = preparation["run"]
    # CEG retired requirements-runtime.lock for uv.lock: its own installer is the
    # hash-verified path (uv sync --locked; uv bootstrapped with --require-hashes).
    assert 'PYTHON="$native_python" bash "$subject/tools/deps/install_locked.sh" runtime' in run
    assert "requirements-runtime.lock" not in run
    assert 'test "$(git -C "$subject" rev-parse HEAD)" = "$CEG_SUBJECT_SHA"' in run
    assert "L9_CEG_NATIVE_REPO=" in run and "L9_CEG_NATIVE_PYTHON=" in run
    assert "GITHUB_ENV" in run
    assert "validate_domain.py" in run
    assert not preparation.get("continue-on-error", False)
    assert "if" not in checkout and "if" not in preparation


def test_ceg_revision_is_the_single_pin() -> None:
    """Workflows read CEG_REVISION. They do not carry a second copy of it."""
    assignment = (ROOT / "tests/contracts/ceg_revision.py").read_text(encoding="utf-8")
    assert assignment.count(f'CEG_REVISION = "{CEG_REVISION}"') == 1
    allowed = {
        (ROOT / "tests/contracts/ceg_revision.py").resolve(),
        (ROOT / "tests/fixtures/ceg/plasticos.spec.yaml").resolve(),
        (ROOT / "tests/fixtures/ceg/plasticos.spec.provenance.json").resolve(),
        # The pair record binds the pin, as the provenance JSON does (M-L5C-PIN).
        (ROOT / "tests/fixtures/ceg/plasticos.pair.json").resolve(),
    }
    retired = (
        "e9e6ceb669d37bd75dc9bded206105b5875a9c60",
        "5d06649ed5587463c11b02594ce26b5ef4ad1733",
        "296082d69f7cda1f633a9f1d11b6366bbc976be4",
        "8e90ef0d09e3094ef27fbf61d2c59abac0cc40dd",
        "84bd422d45d01b86fc92034ccacf92307a766346",
        "1ebf9467d6e2ba75adf398409fdef6daf322d7e5",
        "f356d574e0d0fb433f0ea8459457823e9a1d7d72",
        "d5493ec9ae6acf6c48d861595fc43a7add952a38",
        "d76456ab88b19f9bfec9546b35640ba1b3f6d171",
        "6a844c9781eef3d2082a96903c4af26703d614f8",
        "c01fd5573ac584024d5e62437c9bcf6d69fe7eea",
        "596284db73417c409b602085e4f9c920eab66a99",
    )
    skip_dirs = {".git", ".venv", "__pycache__"}
    # ROOT/.ci-subjects holds the peer checkouts CI clones inside ROOT (ci.yml):
    # their files are Gate's and CEG's, not EIE's, and may cite the pin as
    # evidence. Only that directory is exempt: parts are matched relative to
    # ROOT, so ROOT's own location and a nested .ci-subjects stay EIE's.
    peer_checkouts = (".ci-subjects",)
    for path in ROOT.rglob("*"):
        parts = path.relative_to(ROOT).parts
        if (
            not path.is_file()
            or parts[:1] == peer_checkouts
            or any(part in skip_dirs for part in parts)
        ):
            continue
        if path.suffix not in {".py", ".yml", ".yaml", ".json", ".md"}:
            continue
        if path.resolve() in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        assert CEG_REVISION not in text
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert CEG_REVISION not in text
        assert all(old not in text for old in retired)
        if "Quantum-L9/Cognitive.Engine.Graphs" in text:
            assert "tests/contracts/ceg_revision.py" in text


def _single_pin_tree(root: Path) -> None:
    contracts = root / "tests/contracts"
    contracts.mkdir(parents=True)
    (contracts / "ceg_revision.py").write_text(
        f'CEG_REVISION = "{CEG_REVISION}"\n', encoding="utf-8"
    )


def test_the_single_pin_scan_skips_only_peer_checkouts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A peer checkout under .ci-subjects may cite the pin; an EIE-owned file may not."""
    module = sys.modules[__name__]
    _single_pin_tree(tmp_path)
    peer = tmp_path / ".ci-subjects/gate-peer/docs/campaigns"
    peer.mkdir(parents=True)
    (peer / "EVIDENCE.md").write_text(f"CEG `{CEG_REVISION}`\n", encoding="utf-8")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    test_ceg_revision_is_the_single_pin()

    owned = tmp_path / "docs/campaigns"
    owned.mkdir(parents=True)
    (owned / "EVIDENCE.md").write_text(f"CEG `{CEG_REVISION}`\n", encoding="utf-8")
    with pytest.raises(AssertionError):
        test_ceg_revision_is_the_single_pin()


def test_audit_495_an_eie_checkout_under_a_ci_subjects_directory_is_still_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AUDIT #495: the exemption is ``ROOT/.ci-subjects``, not a component of ROOT's own path.

    EIE checked out as another repository's peer (``<ws>/.ci-subjects/eie``) is
    still EIE: a second copy of the pin in its own files must fail, never pass
    because every path under ROOT carries ``.ci-subjects``.
    """
    module = sys.modules[__name__]
    root = tmp_path / ".ci-subjects" / "eie"
    _single_pin_tree(root)
    owned = root / "docs/campaigns"
    owned.mkdir(parents=True)
    (owned / "EVIDENCE.md").write_text(f"CEG `{CEG_REVISION}`\n", encoding="utf-8")
    monkeypatch.setattr(module, "ROOT", root)
    with pytest.raises(AssertionError):
        test_ceg_revision_is_the_single_pin()


def test_audit_495_a_nested_ci_subjects_directory_is_eie_owned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AUDIT #495: only the peer checkouts CI clones at ``ROOT/.ci-subjects`` are skipped.

    A directory of that name anywhere else in EIE holds EIE's own files.
    """
    module = sys.modules[__name__]
    _single_pin_tree(tmp_path)
    nested = tmp_path / "docs/.ci-subjects"
    nested.mkdir(parents=True)
    (nested / "EVIDENCE.md").write_text(f"CEG `{CEG_REVISION}`\n", encoding="utf-8")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    with pytest.raises(AssertionError):
        test_ceg_revision_is_the_single_pin()


def _compatible_ceg_bytes() -> bytes:
    """CEG's tenant spec as vendored in-repo (tests/fixtures/ceg), not a sibling checkout.

    Never derived from the EIE specimen: a CEG spec built from EIE's own
    declarations would make the typed row-contract comparison circular.
    """
    return (ROOT / "tests/fixtures/ceg/plasticos.spec.yaml").read_bytes()


def test_pair_ceg_native_cli_gets_exact_original_snapshot(tmp_path: Path, monkeypatch) -> None:
    from scripts import check_domain_compatibility as pair

    ceg_repo = tmp_path / "ceg-subject"
    (ceg_repo / "tools").mkdir(parents=True)
    (ceg_repo / "tools/validate_domain.py").write_bytes(
        b"# fixture validator; subprocess is patched\n"
    )
    # The pair check refuses a non-executable interpreter before any subprocess.
    ceg_python = tmp_path / "python"
    ceg_python.write_bytes(b"#!/bin/sh\nexit 99\n")
    ceg_python.chmod(0o700)
    ceg_bytes = _compatible_ceg_bytes()
    eie = tmp_path / "eie.yaml"
    ceg = tmp_path / "ceg.yaml"
    eie.write_bytes(GOOD)
    ceg.write_bytes(ceg_bytes)
    args = argparse.Namespace(
        eie_spec=eie,
        ceg_spec=ceg,
        eie_receipt=None,
        ceg_receipt=None,
        ceg_repo=ceg_repo,
        ceg_python=ceg_python,
        field_mappings=None,
        output=tmp_path / "report.json",
    )
    snapshots = []

    def diagnostic_run(command, **_kwargs):
        if "rev-parse" in command:
            return SimpleNamespace(returncode=0, stdout=CEG_REVISION, stderr="")
        snapshots.append(Path(command[2]).read_bytes())
        assert command[3:] == [
            "--root",
            str(Path(command[2]).parent),
            "--strict",
            "--complete",
            "--json",
        ]
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(pair.subprocess, "run", diagnostic_run)
    report, code = pair.check_pair(args)
    assert snapshots == [ceg_bytes]
    assert report["ceg_sha256"] == hashlib.sha256(ceg_bytes).hexdigest()
    assert code == 2  # Diagnostic fixture only; no real native CLI approval witness.
    assert report["release_ready"] is False


def test_pair_real_pinned_ceg_native_cli_and_compatibility(
    tmp_path: Path, ceg_native_subject
) -> None:
    """Run CEG's real CLI offline, retaining both native schemas and compatibility."""
    from scripts import check_domain_compatibility as pair

    ceg_repo, ceg_python, ceg_bytes = ceg_native_subject
    eie, ceg = tmp_path / "eie.yaml", tmp_path / "ceg.yaml"
    eie.write_bytes(GOOD)
    ceg.write_bytes(ceg_bytes)
    report, code = pair.check_pair(
        argparse.Namespace(
            eie_spec=eie,
            ceg_spec=ceg,
            eie_receipt=None,
            ceg_receipt=None,
            ceg_repo=ceg_repo,
            ceg_python=ceg_python,
            field_mappings=None,
            output=tmp_path / "diagnostic.json",
        )
    )
    assert report["ceg_native"]["status"] == "Passed", report
    assert report["ceg_native"]["evidence"]["exit_code"] == 0
    assert report["ceg_source_revision"] == CEG_REVISION
    assert report["ceg_sha256"] == hashlib.sha256(ceg_bytes).hexdigest()
    assert (
        report["ceg_validator_sha256"]
        == hashlib.sha256((ceg_repo / "tools/validate_domain.py").read_bytes()).hexdigest()
    )
    assert report["eie_native"]["status"] == "Passed"
    assert report["compatibility"]["verdict"] == "pass"
    assert code == 2 and report["release_ready"] is False
    assert all(item["status"] == "Unknown" for item in report["approvals"].values())


@pytest.mark.parametrize("seam", ["native_bytes", "scan_template"])
def test_parent_workflow_wiring_refuses_duplicate(seam: str) -> None:
    from app.services import domain_spec_workflow as workflow

    with pytest.raises(DomainPublicationError, match="Invalid.*YAML"):
        if seam == "native_bytes":
            workflow._native_bytes(DUPLICATES["name"], "plasticos")
        else:
            workflow.scan_to_seed(
                [], DUPLICATES["name"], tenant_id="plasticos", source_identifier="crm"
            )


async def test_parent_workflow_wiring_materialize_reparse_refuses_duplicate(monkeypatch) -> None:
    from app.services import domain_spec_workflow as workflow

    digest = hashlib.sha256(GOOD).hexdigest()
    record = SimpleNamespace(
        tenant_id="plasticos",
        domain="plasticos",
        node_label="Facility",
        discovery_spec_sha256=digest,
        ownership_contract_version=1,
        approval_status="approved",
        batch_run_id="test-only-batch",
        reviewed_by="test-only-reviewer",
        reviewed_at=datetime(2026, 1, 1, tzinfo=UTC),
        field_name="novel_field",
        field_type="string",
        source="crm",
        fill_rate=0.9,
        avg_confidence=0.9,
    )
    monkeypatch.setattr(
        workflow.pg_store, "get_approved_schema_proposals", AsyncMock(return_value=[record])
    )
    original_dump = workflow.yaml.safe_dump
    original_parse = workflow.parse_native_yaml
    generated = []
    parsed = []

    def duplicate_generated_yaml(candidate, **kwargs):
        serialized = original_dump(candidate, **kwargs)
        assert "novel_field" in serialized
        duplicate = "name: other\n" + serialized
        generated.append(duplicate.encode("utf-8"))
        return duplicate

    def observe_parse(content):
        parsed.append(content)
        return original_parse(content)

    monkeypatch.setattr(workflow.yaml, "safe_dump", duplicate_generated_yaml)
    monkeypatch.setattr(workflow, "parse_native_yaml", observe_parse)
    with pytest.raises(yaml.YAMLError, match="[Dd]uplicate"):
        await workflow.materialize_audited_spec(
            _parse(GOOD),
            tenant_id="plasticos",
            domain="plasticos",
            node_label="Facility",
            discovery_specs={digest: GOOD},
        )
    assert len(generated) == 1
    assert parsed == [GOOD, generated[0]]
