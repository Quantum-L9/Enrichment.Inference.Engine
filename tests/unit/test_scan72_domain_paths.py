"""SCAN-72 py/path-injection (#923-#926): a domain never reads outside its root.

docs/campaigns/last-mile-11-30-26/lanes/SCAN-72-app-alerts.md. The domain name
comes from the request (`resolve_cartridge_id`), so a name or a file it reaches
must stay inside the domain root: `..`, an absolute path, or a symlink that
leaves the root is refused. The published path already opens every component
with O_NOFOLLOW; the legacy path read through `exists()`/`read_bytes()`, which
follow a symlink out of the root.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.engines.domain_yaml_reader import DomainPublicationError, DomainYamlReader

pytestmark = pytest.mark.unit

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/cartridges/freight-carriers/spec.yaml"
DOMAIN = "freight-carriers"


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    """A valid spec that lives outside the domain root."""
    target = tmp_path / "outside"
    target.mkdir()
    shutil.copy(FIXTURE, target / "spec.yaml")
    return target


@pytest.fixture
def root(tmp_path: Path) -> Path:
    domains = tmp_path / "domains"
    domains.mkdir()
    return domains


def test_a_spec_inside_the_root_still_loads(root: Path) -> None:
    (root / DOMAIN).mkdir()
    shutil.copy(FIXTURE, root / DOMAIN / "spec.yaml")
    assert DomainYamlReader(root).load(DOMAIN) is not None


def test_a_spec_file_symlinked_out_of_the_root_is_refused(root: Path, outside: Path) -> None:
    (root / DOMAIN).mkdir()
    (root / DOMAIN / "spec.yaml").symlink_to(outside / "spec.yaml")
    with pytest.raises(ValueError, match="outside the domain root"):
        DomainYamlReader(root).load(DOMAIN)


def test_a_domain_directory_symlinked_out_of_the_root_is_refused(root: Path, outside: Path) -> None:
    (root / DOMAIN).symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="outside the domain root"):
        DomainYamlReader(root).load(DOMAIN)


def test_a_flat_spec_symlinked_out_of_the_root_is_refused(root: Path, outside: Path) -> None:
    (root / f"{DOMAIN}.yaml").symlink_to(outside / "spec.yaml")
    with pytest.raises(ValueError, match="outside the domain root"):
        DomainYamlReader(root).load(DOMAIN)


def test_a_symlink_that_stays_inside_the_root_is_allowed(root: Path) -> None:
    (root / "store").mkdir()
    shutil.copy(FIXTURE, root / "store" / "spec.yaml")
    (root / DOMAIN).mkdir()
    (root / DOMAIN / "spec.yaml").symlink_to(root / "store" / "spec.yaml")
    assert DomainYamlReader(root).load(DOMAIN) is not None


@pytest.mark.parametrize(
    "name",
    ["..", "../outside", "/etc", "/etc/passwd", "a/../../outside", "freight/../.."],
)
def test_a_traversing_or_absolute_name_is_refused(root: Path, name: str) -> None:
    with pytest.raises(ValueError, match="Invalid domain id"):
        DomainYamlReader(root).load(name)


def test_a_published_root_refuses_a_traversing_name(root: Path) -> None:
    reader = DomainYamlReader(root, require_published=True)
    with pytest.raises((ValueError, DomainPublicationError)):
        reader.load("../outside")
