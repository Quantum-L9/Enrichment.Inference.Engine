"""SCAN-72 py/overly-permissive-file (#1768) and insecure-file-permissions (#1260).

docs/campaigns/last-mile-11-30-26/lanes/SCAN-72-app-alerts.md. The publication
store's contract (tests/unit/test_native_pair_artifact_security.py) is an
installed revision of 0o550: no write bit, no access for others. Every
directory and file the store creates must hold to it: nothing for others, and
no write bit on what is published. The umask is cleared while a store is built
so the test sees the modes the code asks for, not what a umask hides.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.services import domain_spec_workflow as workflow

pytestmark = pytest.mark.unit

TENANT = "acme-test"
SHA = "a" * 64


@pytest.fixture
def no_umask() -> Iterator[None]:
    previous = os.umask(0)
    try:
        yield
    finally:
        os.umask(previous)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.lstat().st_mode)


def _publish(root: Path) -> None:
    with workflow._store(root, TENANT, create=True) as (tenant_fd, revisions_fd):
        workflow._install_revision(revisions_fd, SHA, b"spec bytes", {"test": True})
        workflow._replace_pointer(tenant_fd, SHA)


@pytest.mark.usefixtures("no_umask")
def test_nothing_the_store_creates_is_accessible_to_others(tmp_path: Path) -> None:
    root = tmp_path / "published" / "domains"
    _publish(root)
    created = [
        tmp_path / "published",
        root,
        root / TENANT,
        root / TENANT / "revisions",
        root / TENANT / "current.json",
        root / TENANT / ".publication.lock",
        root / TENANT / "revisions" / SHA,
        root / TENANT / "revisions" / SHA / "spec.yaml",
        root / TENANT / "revisions" / SHA / "receipt.json",
    ]
    for path in created:
        assert _mode(path) & stat.S_IRWXO == 0, f"{path} grants others {oct(_mode(path))}"


@pytest.mark.usefixtures("no_umask")
def test_published_files_and_the_revision_carry_no_write_bit(tmp_path: Path) -> None:
    root = tmp_path / "domains"
    _publish(root)
    revision = root / TENANT / "revisions" / SHA
    assert _mode(revision) == 0o550
    for path in (
        revision / "spec.yaml",
        revision / "receipt.json",
        root / TENANT / "current.json",
    ):
        assert _mode(path) & 0o222 == 0, f"{path} is writable: {oct(_mode(path))}"
        assert _mode(path) & stat.S_IRUSR, f"{path} is not readable by its owner"


@pytest.mark.usefixtures("no_umask")
def test_store_files_are_readable_by_their_owner_only(tmp_path: Path) -> None:
    """The publisher and the reader are one user; the group was never a reader (#1768)."""
    root = tmp_path / "domains"
    _publish(root)
    files = [path for path in root.rglob("*") if path.is_file()]
    assert {path.name for path in files} == {
        "spec.yaml",
        "receipt.json",
        "current.json",
        ".publication.lock",
    }
    for path in files:
        assert _mode(path) & (stat.S_IRWXG | stat.S_IRWXO) == 0, f"{path} is {oct(_mode(path))}"


@pytest.mark.usefixtures("no_umask")
def test_store_directories_are_owner_writable_and_closed_to_others(tmp_path: Path) -> None:
    root = tmp_path / "domains"
    _publish(root)
    for path in (root, root / TENANT, root / TENANT / "revisions"):
        assert _mode(path) == 0o750, f"{path} is {oct(_mode(path))}"
