"""A published revision is parsed and validated once per identity, checked on every load.

`DomainYamlReader.load` reads the pointer, the receipt and the spec bytes on
every call and binds the bytes to the pointer's digest. What an unchanged
revision reuses is the YAML parse and native-shape validation of those bytes:
the same tenant and the same sha256 are the same document. The identity is the
fingerprint the reader already computes (revision sha256, receipt digest,
pointer digest); any change to it, or `invalidate()`, admits the bytes afresh.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, tzinfo
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from app.engines import domain_yaml_reader as reader_module
from app.engines.domain_yaml_reader import DomainPublicationError, DomainYamlReader
from tests.unit.test_effective_domain_reader import _publish

pytestmark = pytest.mark.unit

TENANT = "plasticos"


@contextmanager
def _admissions() -> Iterator[tuple[MagicMock, MagicMock]]:
    """Count the two expensive steps of an admission: the YAML parse and the validation."""
    with (
        patch.object(
            reader_module, "parse_native_yaml", wraps=reader_module.parse_native_yaml
        ) as parse,
        patch.object(reader_module, "validate_spec", wraps=reader_module.validate_spec) as validate,
    ):
        yield parse, validate


def test_unchanged_revision_is_parsed_and_validated_once(tmp_path: Path) -> None:
    _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    with _admissions() as (parse, validate):
        loaded = [reader.load(TENANT) for _ in range(5)]

    assert (parse.call_count, validate.call_count) == (1, 1)
    assert all(config == loaded[0] for config in loaded)
    assert loaded[0] == DomainYamlReader(tmp_path, require_published=True).load(TENANT)


def test_every_load_still_reads_and_binds_the_published_files(tmp_path: Path) -> None:
    _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    reader.load(TENANT)
    with (
        patch.object(
            reader, "_read_published_file", wraps=reader._read_published_file
        ) as read_file,
        patch.object(
            reader_module, "_validate_receipt", wraps=reader_module._validate_receipt
        ) as validate_receipt,
    ):
        for _ in range(3):
            reader.load(TENANT)

    names = [call.args[0][-1] for call in read_file.call_args_list]
    # Per load: the pointer and the receipt are read, and read again to prove
    # neither moved during admission; the spec bytes are read once and hashed.
    assert names.count("current.json") == 6
    assert names.count("receipt.json") == 6
    assert names.count("spec.yaml") == 3
    assert validate_receipt.call_count == 3


def test_new_pointer_admits_the_new_revision_once(tmp_path: Path) -> None:
    _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    with _admissions() as (parse, validate):
        assert reader.load(TENANT).version == "0.3.0"
        _publish(tmp_path, version="0.4.0")
        first = reader.load(TENANT)
        second = reader.load(TENANT)

    assert (first.version, second.version) == ("0.4.0", "0.4.0")
    assert first.source_sha256 == second.source_sha256
    assert (parse.call_count, validate.call_count) == (2, 2)


def test_pointer_back_to_an_earlier_revision_is_admitted_afresh(tmp_path: Path) -> None:
    earlier, _ = _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    pointer = tmp_path / TENANT / "current.json"
    earlier_pointer = pointer.read_bytes()
    with _admissions() as (parse, _validate):
        reader.load(TENANT)
        _publish(tmp_path, version="0.4.0")
        reader.load(TENANT)
        pointer.write_bytes(earlier_pointer)
        restored = reader.load(TENANT)

    assert restored.version == "0.3.0"
    assert restored.source_sha256 == earlier.name
    assert parse.call_count == 3


def test_rewritten_pointer_bytes_are_a_new_identity(tmp_path: Path) -> None:
    revision, _ = _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    with _admissions() as (parse, validate):
        reader.load(TENANT)
        reader.load(TENANT)
        # Same revision, different pointer bytes: not the identity that was admitted.
        (tmp_path / TENANT / "current.json").write_text(
            json.dumps({"sha256": revision.name, "schema": "eie.domain-current/v1"}, indent=2),
            encoding="utf-8",
        )
        assert reader.load(TENANT).source_sha256 == revision.name

    assert (parse.call_count, validate.call_count) == (2, 2)


@pytest.mark.parametrize("domain_id", [TENANT, None])
def test_invalidate_forces_a_fresh_admission(tmp_path: Path, domain_id: str | None) -> None:
    _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    with _admissions() as (parse, validate):
        reader.load(TENANT)
        reader.load(TENANT)
        reader.invalidate(domain_id)
        reader.load(TENANT)

    assert (parse.call_count, validate.call_count) == (2, 2)


def test_tampered_revision_is_refused_on_the_load_that_reads_it(tmp_path: Path) -> None:
    revision, _ = _publish(tmp_path)
    path = revision / "spec.yaml"
    original = path.read_bytes()
    reader = DomainYamlReader(tmp_path, require_published=True)
    expected = reader.load(TENANT)
    reader.load(TENANT)

    stat = path.stat()
    path.write_bytes(original.replace(b"0.3.0", b"9.3.0", 1))
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    for _ in range(2):
        with pytest.raises(DomainPublicationError, match="digest"):
            reader.load(TENANT)

    # The approved bytes are served again only by a load that reads them back.
    path.write_bytes(original)
    assert reader.load(TENANT) == expected


def test_receipt_that_stops_validating_is_refused_for_an_unchanged_revision(
    tmp_path: Path,
) -> None:
    """The receipt is judged on every load: its `reviewed_at` is checked against the clock."""
    _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    reader.load(TENANT)
    reader.load(TENANT)

    class _EarlierClock(datetime):
        """A clock that reads a year before the receipt's `reviewed_at`."""

        @classmethod
        def now(cls, tz: tzinfo | None = None) -> _EarlierClock:
            return cls(2025, 1, 1, tzinfo=tz)

    with (
        patch.object(reader_module, "datetime", _EarlierClock),
        pytest.raises(DomainPublicationError, match="not future"),
    ):
        reader.load(TENANT)
    assert reader.load(TENANT).version == "0.3.0"


def test_caller_mutation_cannot_poison_a_reused_revision(tmp_path: Path) -> None:
    _publish(tmp_path)
    reader = DomainYamlReader(tmp_path, require_published=True)
    pristine = DomainYamlReader(tmp_path, require_published=True).load(TENANT)

    for _ in range(2):
        config = reader.load(TENANT)
        # Each of these would refuse or misreport the next load if a caller's
        # copy were the object the reader checks and serves.
        config.raw_spec["version"] = "0.1.0-seed"
        config.raw_spec["inference_rules_path"] = "rules/other.yaml"
        config.raw_spec["metadata"] = {"draft_only": True}
        config.raw_spec["inference_rules"].clear()
        config.raw_spec["ontology"]["nodes"].clear()
        config.node_schemas["Facility"].properties.clear()
        config.node_schemas["Facility"].enrichment_hints.priority_fields.clear()
        config.version = "9.9.9"
        config.source_sha256 = "0" * 64

    assert reader.load(TENANT) == pristine


def test_legacy_spec_is_parsed_once_per_content(tmp_path: Path) -> None:
    path = tmp_path / "acme.yaml"
    spec = {"domain": "acme", "ontology": {"nodes": [{"label": "Partner", "properties": ["id"]}]}}
    path.write_text(yaml.safe_dump(spec), encoding="utf-8")
    reader = DomainYamlReader(tmp_path)
    with _admissions() as (parse, _validate):
        reader.load("acme")
        reader.load("acme")
        assert parse.call_count == 1
        spec["ontology"]["nodes"][0]["properties"].append("name")
        path.write_text(yaml.safe_dump(spec), encoding="utf-8")
        assert reader.load("acme").node_schemas["Partner"].properties == {
            "id": "string",
            "name": "string",
        }
    assert parse.call_count == 2
