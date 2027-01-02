"""A publication reviewed by "the operator" names the private record of the approval and its digest.

Every record, commit and digest below is invented. None of them is an approval.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import yaml

from app.engines.domain_yaml_reader import DomainPublicationError, DomainYamlReader
from app.services import domain_spec_workflow as workflow
from scripts import domain_spec_operator as operator_cli
from tests.integration.test_native_domain_publication import _proposal_and_decisions, _spec

pytestmark = pytest.mark.unit

COMMIT, DIGEST = "a" * 40, "b" * 64
RECORD = f"release-approval:FIXTURE-ONLY-NOT-AN-APPROVAL@{COMMIT} sha256:{DIGEST}"


def _publish(root: Path, reviewed_by: str, approval_ref: str) -> dict:
    value = _spec()
    return workflow.publish_effective_spec(
        root,
        "alpha",
        value,
        reviewed_input_sha256=hashlib.sha256(value).hexdigest(),
        reviewed_by=reviewed_by,
        approval_ref=approval_ref,
    )


def test_the_operator_with_the_private_record_is_published_without_a_name(tmp_path: Path) -> None:
    receipt = _publish(tmp_path, "the operator", RECORD)
    assert (receipt["reviewed_by"], receipt["approval_ref"]) == ("the operator", RECORD)
    assert receipt["reviewed_input_sha256"] == hashlib.sha256(_spec()).hexdigest()
    config = DomainYamlReader(tmp_path, require_published=True).load("alpha")
    assert config.approval_ref == RECORD


@pytest.mark.parametrize("reviewer", ["the operator", "The Operator", "operator", "the  operator"])
@pytest.mark.parametrize(
    "reference",
    [
        "approved in chat",
        "https://github.com/example/example/issues/1#issuecomment-1",
        f"release-approval:FIXTURE@{COMMIT}",
        f"release-approval:FIXTURE sha256:{DIGEST}",
        f"release-approval:FIXTURE@{COMMIT[:12]} sha256:{DIGEST}",
        f"release-approval:FIXTURE@{COMMIT} sha256:{DIGEST[:12]}",
        f"release-approval:@{COMMIT} sha256:{DIGEST}",
        f"{RECORD} and more",
    ],
)
def test_the_operator_without_record_commit_and_digest_is_refused(
    tmp_path: Path, reviewer: str, reference: str
) -> None:
    with pytest.raises(DomainPublicationError, match="release-approval:<record>"):
        _publish(tmp_path, reviewer, reference)
    assert list(tmp_path.iterdir()) == []


def test_a_named_reviewer_keeps_the_free_reference(tmp_path: Path) -> None:
    receipt = _publish(tmp_path, "Fixture Reviewer", "fixture-only")
    assert receipt["approval_ref"] == "fixture-only"


def test_another_record_cannot_take_the_place_of_the_first(tmp_path: Path) -> None:
    first = _publish(tmp_path, "the operator", RECORD)
    with pytest.raises(DomainPublicationError, match="conflicting review evidence"):
        _publish(tmp_path, "the operator", RECORD.replace(DIGEST, "c" * 64))
    assert _publish(tmp_path, "the operator", RECORD) == first


async def test_refused_before_a_decision_reaches_the_ledger(tmp_path: Path, monkeypatch) -> None:
    audit = AsyncMock()
    monkeypatch.setattr(workflow.pg_store, "persist_schema_proposal_batch", audit)
    base = _spec()
    proposal, decisions = _proposal_and_decisions(base)
    with pytest.raises(DomainPublicationError, match="release-approval:<record>"):
        await workflow.approve_and_publish(
            tmp_path,
            "alpha",
            yaml.safe_load(base),
            proposal,
            decisions,
            node_label="Facility",
            batch_run_id="fixture-batch-1",
            reviewed_input_sha256="f" * 64,
            reviewed_by="the operator",
            approval_ref="fixture-only",
            source_sha256=hashlib.sha256(base).hexdigest(),
        )
    audit.assert_not_awaited()
    assert list(tmp_path.iterdir()) == []


def test_the_command_takes_the_same_reference(tmp_path: Path, capsys) -> None:
    spec, store = tmp_path / "spec.yaml", tmp_path / "store"
    spec.write_bytes(_spec())
    store.mkdir()
    command = ["publish", "--root", str(store), "--tenant", "alpha", "--spec", str(spec)]
    command += ["--reviewed-input-sha256", hashlib.sha256(_spec()).hexdigest()]
    command += ["--reviewed-by", "the operator", "--approval-ref"]
    assert operator_cli.main([*command, "fixture-only"]) != 0
    assert list(store.iterdir()) == []
    capsys.readouterr()
    assert operator_cli.main([*command, RECORD]) == 0
    assert json.loads(capsys.readouterr().out)["receipt"]["approval_ref"] == RECORD
