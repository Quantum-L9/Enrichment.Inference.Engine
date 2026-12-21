"""The EIE cartridge contract export (lane 4): schema, index, drift and validator CLI.

``tools/cartridge_contract.py`` generates ``docs/contracts/cartridge/`` from the
validator EIE runs (``validate_spec``) and exposes that validator as a CLI. These
tests hold the two views of the contract together: every fixture cartridge is
accepted by both, a known-bad cartridge is refused by both, the committed files
equal a regeneration, and the CLI's output is stable.
"""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from app.engines.native_yaml import parse_native_yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import cartridge_contract as contract  # noqa: E402

pytestmark = pytest.mark.unit

FIXTURES = sorted((ROOT / "tests/fixtures/cartridges").glob("*/spec.yaml"))


def _schema() -> dict[str, Any]:
    return json.loads((ROOT / contract.SCHEMA_FILE).read_text("utf-8"))


def _schema_errors(document: Any) -> list[str]:
    validator = jsonschema.Draft202012Validator(_schema())
    return [error.message for error in validator.iter_errors(document)]


def _write_cartridge(root: Path, document: dict[str, Any]) -> Path:
    path = root / str(document.get("name", "unnamed")) / "spec.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(document, sort_keys=False), "utf-8")
    return path


def test_the_schema_is_a_valid_draft_2020_12_schema() -> None:
    schema = _schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["x-schema-version"] == contract.SCHEMA_VERSION
    assert schema["$id"] == contract.SCHEMA_ID


def test_there_are_fixture_cartridges() -> None:
    assert len(FIXTURES) >= 2


@pytest.mark.parametrize("spec", FIXTURES, ids=lambda p: p.parent.name)
def test_every_fixture_cartridge_passes_the_schema_and_the_validator(spec: Path) -> None:
    assert _schema_errors(parse_native_yaml(spec.read_bytes())) == []
    result = contract.validate_file(spec)
    assert result == {
        "ok": True,
        "file": spec.as_posix(),
        "tenant": spec.parent.name,
        "errors": [],
    }


def _base() -> dict[str, Any]:
    document = parse_native_yaml(FIXTURES[0].read_bytes())
    assert isinstance(document, dict)
    return document


def _first_property(document: dict[str, Any]) -> dict[str, Any]:
    prop = document["ontology"]["nodes"][0]["properties"][0]
    assert isinstance(prop, dict)
    return prop


def _mutations() -> list[tuple[str, Any]]:
    def without_ontology(d: dict[str, Any]) -> None:
        del d["ontology"]

    def ceg_gates(d: dict[str, Any]) -> None:
        d["gates"] = ["min_score"]

    def ceg_ranking(d: dict[str, Any]) -> None:
        d["ontology"]["nodes"][0]["ranking"] = {"weights": [1]}

    def retired_type(d: dict[str, Any]) -> None:
        _first_property(d)["type"] = "dict"

    def bad_version(d: dict[str, Any]) -> None:
        d["version"] = "1.0"

    def empty_evidence_classes(d: dict[str, Any]) -> None:
        _first_property(d)["evidence_classes"] = []

    def list_without_items(d: dict[str, Any]) -> None:
        prop = _first_property(d)
        prop["type"] = "list"
        prop.pop("items", None)

    def unknown_hint(d: dict[str, Any]) -> None:
        d["ontology"]["nodes"][0]["enrichment_hints"] = {
            "objective_template": "x",
            "surprise": True,
        }

    def legacy_identity(d: dict[str, Any]) -> None:
        d["domain"] = {"id": d["name"]}

    return [
        ("without_ontology", without_ontology),
        ("ceg_gates", ceg_gates),
        ("ceg_ranking", ceg_ranking),
        ("retired_type", retired_type),
        ("bad_version", bad_version),
        ("empty_evidence_classes", empty_evidence_classes),
        ("list_without_items", list_without_items),
        ("unknown_hint", unknown_hint),
        ("legacy_identity", legacy_identity),
    ]


@pytest.mark.parametrize(("case", "mutate"), _mutations(), ids=[c for c, _ in _mutations()])
def test_a_known_bad_cartridge_fails_both(case: str, mutate: Any, tmp_path: Path) -> None:
    document = copy.deepcopy(_base())
    mutate(document)
    assert _schema_errors(document), f"{case}: the schema accepted a bad cartridge"
    result = contract.validate_file(_write_cartridge(tmp_path, document))
    assert result["ok"] is False, case
    (error,) = result["errors"]
    assert (error["path"], error["code"]) == ("$", "spec_invalid")
    assert error["message"]


def _single_node_base() -> dict[str, Any]:
    single = [
        p for p in FIXTURES if len(parse_native_yaml(p.read_bytes())["ontology"]["nodes"]) == 1
    ]
    assert single, "a single-node fixture cartridge is needed"
    document = parse_native_yaml(single[0].read_bytes())
    assert isinstance(document, dict)
    return document


def test_a_rule_with_a_null_node_in_a_single_node_spec_passes_both(tmp_path: Path) -> None:
    document = copy.deepcopy(_single_node_base())
    field = document["ontology"]["nodes"][0]["properties"][0]["name"]
    document.pop("inference_rules_path", None)
    document["inference_rules"] = [
        {
            "rule_id": "null-node-binds-to-the-only-node",
            "node": None,
            "conditions": [{"field": field, "operator": "EQUALS", "value": "x"}],
            "outputs": [{"field": field, "value_expr": "y", "derivation_type": "lookup"}],
            "confidence": 0.5,
            "rule_or_model_version": "1",
        }
    ]
    assert _schema_errors(document) == []
    result = contract.validate_file(_write_cartridge(tmp_path, document))
    assert result["ok"] is True, result


PLASTICOS = ROOT / "domains/plasticos/spec.yaml"


def test_a_relationship_endpoint_passes_both(tmp_path: Path) -> None:
    document = parse_native_yaml(PLASTICOS.read_bytes())
    assert "targetedge" in document["sync"]["endpoints"][1]
    assert _schema_errors(document) == []
    result = contract.validate_file(_write_cartridge(tmp_path, document))
    assert result["ok"] is True, result


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (0, {"targetedge": "TRANSACTED_WITH"}),
        (0, {"refnamespace": "res partner"}),
        (1, {"targetnode": "Facility"}),
        (1, {"idproperty": "facility_id"}),
        (1, {"refnamespace": "res.partner"}),
        (1, {"tonode": None}),
        (1, {"batchstrategy": None}),
        (1, {"observedfrom": []}),
        (1, {"observedfrom": [{"provider": "odoo"}]}),
    ],
)
def test_a_malformed_relationship_endpoint_fails_both(
    index: int, change: dict[str, Any], tmp_path: Path
) -> None:
    document = parse_native_yaml(PLASTICOS.read_bytes())
    document["sync"]["endpoints"][index].update(change)
    assert _schema_errors(document), f"{change}: the schema accepted a bad endpoint"
    assert contract.validate_file(_write_cartridge(tmp_path, document))["ok"] is False


def test_an_unhashable_sync_method_is_a_typed_failure_in_both(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document = copy.deepcopy(_base())
    document["sync"] = {
        "endpoints": [
            {
                "path": "/v1/sync/elsewhere",
                "targetnode": "Elsewhere",
                "idproperty": "id",
                "method": [],
            }
        ]
    }
    assert _schema_errors(document)
    path = _write_cartridge(tmp_path, document)
    assert contract.main(["validate", str(path)]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert [(e["path"], e["code"]) for e in out["errors"]] == [("$", "spec_invalid")]


def test_the_committed_contract_equals_a_regeneration() -> None:
    assert contract.check() == []


def test_the_drift_check_fails_on_any_difference(tmp_path: Path) -> None:
    assert sorted(contract.check(tmp_path)) == sorted(
        path.as_posix() for path in contract.generated_files()
    )
    contract.write(tmp_path)
    assert contract.check(tmp_path) == []
    schema = tmp_path / contract.SCHEMA_FILE
    schema.write_text(
        schema.read_text("utf-8").replace(f'"{contract.SCHEMA_VERSION}"', '"0.0.0"', 1), "utf-8"
    )
    assert contract.check(tmp_path) == [contract.SCHEMA_FILE.as_posix()]


def test_generation_is_deterministic() -> None:
    assert contract.generated_files() == contract.generated_files()


def test_the_index_names_the_schema_once_with_its_sha256_and_version() -> None:
    index = yaml.safe_load((ROOT / contract.INDEX_FILE).read_text("utf-8"))
    entries = [e for e in index["contracts"] if e["path"] == contract.SCHEMA_FILE.as_posix()]
    assert len(entries) == 1
    (entry,) = entries
    digest = hashlib.sha256((ROOT / contract.SCHEMA_FILE).read_bytes()).hexdigest()
    assert (entry["sha256"], entry["schema_version"]) == (digest, contract.SCHEMA_VERSION)


def test_every_validator_only_rule_is_documented_and_in_the_schema() -> None:
    doc = (ROOT / contract.DOC_FILE).read_text("utf-8")
    schema = _schema()
    assert len(contract.VALIDATOR_ONLY) == len(schema["x-validator-only"])
    for rule, owner in contract.VALIDATOR_ONLY:
        assert f"| {rule} | {owner} |" in doc
        assert rule in schema["x-validator-only"]


def test_the_cli_output_is_stable(capsys: pytest.CaptureFixture[str]) -> None:
    spec = FIXTURES[0]
    outputs = []
    for _ in range(2):
        assert contract.main(["validate", str(spec)]) == 0
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1]
    assert outputs[0] == (
        '{"errors":[],"file":"'
        + spec.as_posix()
        + '","ok":true,"tenant":"'
        + spec.parent.name
        + '"}\n'
    )


def test_the_cli_reports_typed_failures(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    document = copy.deepcopy(_base())
    document["version"] = "1.0"
    bad = _write_cartridge(tmp_path, document)
    assert contract.main(["validate", str(bad)]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert [(e["path"], e["code"]) for e in out["errors"]] == [("$", "spec_invalid")]

    unparsable = tmp_path / document["name"] / "broken" / "spec.yaml"
    unparsable.parent.mkdir(parents=True)
    unparsable.write_text("a: 1\na: 2\n", "utf-8")
    assert contract.main(["validate", str(unparsable), "--tenant", document["name"]]) == 1
    assert [e["code"] for e in json.loads(capsys.readouterr().out)["errors"]] == ["yaml_invalid"]

    assert contract.main(["validate", str(bad), "--tenant", "Not A Tenant"]) == 1
    assert [e["code"] for e in json.loads(capsys.readouterr().out)["errors"]] == ["tenant_invalid"]

    assert contract.main(["validate", str(tmp_path / "missing" / "spec.yaml")]) == 1
    assert [e["code"] for e in json.loads(capsys.readouterr().out)["errors"]] == ["unreadable"]


def test_the_cli_runs_as_a_script() -> None:
    completed = subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, str(ROOT / "tools/cartridge_contract.py"), "schema", "--check"],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    assert completed.returncode == 0, completed.stderr
