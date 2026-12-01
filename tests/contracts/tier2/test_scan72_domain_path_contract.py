"""Tier 2: a domain spec is only ever read from inside the domain root.

Contract: docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md (tenant ids, legacy
snapshots, `source_dir`) and lane SCAN-72 (M-SCAN72), alerts #923-#926
`py/path-injection` on app/engines/domain_yaml_reader.py. Path containment is
judged on path components after every symlink is followed, never on
substrings: a legal id that contains `..` as characters (`a..b`) still loads;
`.`/`..` components, absolute names, and symlinks that leave the root are
refused. A relative `inference_rules_path` in a legacy spec keeps resolving
against the tenant directory that holds the spec, also when that spec is an
in-root symlink.

L9_META:
  tier: 2
  domain: domain-spec-loading
  authority: lane SCAN-72 (M-SCAN72), docs/campaigns/last-mile-11-30-26
  pr_class: tier2_test
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_yaml_reader import (
    TENANT_ID_PATTERN,
    DomainYamlReader,
    is_legal_tenant_id,
)

REPO = Path(__file__).resolve().parents[3]
FIXTURE = REPO / "tests" / "fixtures" / "cartridges" / "freight-carriers" / "spec.yaml"


def _spec(name: str, **overrides: Any) -> str:
    raw = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    raw["name"] = name
    raw.update(overrides)
    return yaml.safe_dump(raw, sort_keys=False)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("domain_id", ["a..b", "acme.test", "abc"])
def test_a_legal_id_with_dots_in_one_component_loads(tmp_path: Path, domain_id: str) -> None:
    assert TENANT_ID_PATTERN.match(domain_id)
    _write(tmp_path / domain_id / "spec.yaml", _spec(domain_id))
    config = DomainYamlReader(tmp_path).load(domain_id)
    assert config.source_dir == str((tmp_path / domain_id).resolve())


def test_a_legal_flat_spec_with_dots_loads(tmp_path: Path) -> None:
    _write(tmp_path / "a..b.yaml", _spec("a..b"))
    assert DomainYamlReader(tmp_path).load("a..b") is not None


@pytest.mark.parametrize("name", [".", "..", "./abc", "../abc", "/etc/passwd", "abc/../.."])
def test_a_dot_component_or_absolute_name_is_refused(tmp_path: Path, name: str) -> None:
    assert not is_legal_tenant_id(name)
    with pytest.raises(ValueError, match="Invalid domain id"):
        DomainYamlReader(tmp_path).load(name)


def test_a_symlink_resolving_outside_the_root_is_refused(tmp_path: Path) -> None:
    root, outside = tmp_path / "domains", tmp_path / "outside"
    _write(outside / "spec.yaml", _spec("acme-test"))
    root.mkdir()
    (root / "acme-test").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="outside the domain root"):
        DomainYamlReader(root).load("acme-test")


def test_an_in_root_symlinked_spec_resolves_rules_from_the_tenant_directory(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path / "templates" / "spec.yaml",
        _spec("acme-test", inference_rules=[], inference_rules_path="rules.yaml"),
    )
    (tmp_path / "acme-test").mkdir()
    (tmp_path / "acme-test" / "spec.yaml").symlink_to(tmp_path / "templates" / "spec.yaml")
    config = DomainYamlReader(tmp_path).load("acme-test")
    assert config.inference_rules_path == "rules.yaml"
    assert config.source_dir == str((tmp_path / "acme-test").resolve())
