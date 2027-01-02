"""Trusted operator-only EIE native workflow; no HTTP or automatic promotion.

Run with ``python -m scripts.domain_spec_operator --help`` from the repository.
L9_META:
  tier: 3
  authority: native-domain-supply-chain-g27r-v3
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager, redirect_stdout
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from app.engines.domain_yaml_reader import DomainPublicationError, DomainYamlReader
from app.services import domain_spec_workflow as workflow
from app.services import pg_store


@contextmanager
def _parent(path: str, *, create: bool = False) -> Iterator[tuple[int, str]]:
    """Read/write local operator artifacts without following any symlink."""
    file_path = Path(path).expanduser()
    if ".." in file_path.parts:
        raise DomainPublicationError("Artifact paths cannot contain traversal")
    file_path = file_path.absolute()
    descriptors: list[int] = []
    try:
        opened = os.open(file_path.anchor, workflow._DIRECTORY_FLAGS)
        current_fd = workflow._track_descriptor(descriptors, opened)
        for part in file_path.parts[1:-1]:
            opened = workflow._open_directory(current_fd, part, create=create)
            current_fd = workflow._track_descriptor(descriptors, opened)
        yield current_fd, file_path.name
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _read(path: str) -> bytes:
    with _parent(path) as (parent_fd, name):
        return workflow._read_bytes(parent_fd, name)


def _write(path: str, content: bytes) -> None:
    # New files only: never overwrite an operator's reviewed artifact.
    with _parent(path, create=True) as (parent_fd, name):
        workflow._write_file(parent_fd, name, content, mode=0o600)
        os.fsync(parent_fd)


def _native(path: str, tenant: str) -> dict[str, Any]:
    raw, _ = workflow._native_bytes(_read(path), tenant)
    return raw


@asynccontextmanager
async def _audit_ledger() -> AsyncIterator[None]:
    """Bind the existing audit ledger for one CLI command, then release it.

    The ledger commands read ``schema_proposals`` through ``pg_store``, whose
    session factory exists only after ``init_engine``. A standalone CLI process
    never ran the API startup that calls it, so it binds the configured
    ``DATABASE_URL`` here. An engine the caller already bound is reused and left
    open. The URL is never echoed; the ledger stays audit-only.
    """
    if pg_store._session_factory is not None:
        yield
        return
    from app.core.config import get_settings

    pg_store.init_engine(get_settings().database_url, pool_size=1, max_overflow=0)
    try:
        yield
    finally:
        await pg_store.close_engine()


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        # Ledger rates are Numeric(5, 4). Keep finite rates numeric in the JSON
        # view; a non-finite or unconvertible value is null, never bare NaN.
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError):
            return None
        return number if math.isfinite(number) else None
    if isinstance(value, datetime):
        return value.isoformat()
    return value


@contextmanager
def _directory_fd(parent_fd: int | None, name: str) -> Iterator[int]:
    """Open one existing directory no-follow (relative to ``parent_fd``), always closed."""
    if parent_fd is None:
        fd = os.open(name, workflow._DIRECTORY_FLAGS)
    else:
        fd = os.open(name, workflow._DIRECTORY_FLAGS, dir_fd=parent_fd)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _directory_chain(parent_fd: int | None, names: tuple[str, ...]) -> Iterator[int]:
    """Open ``names`` one inside the next; yield the innermost; close all on exit."""
    with _directory_fd(parent_fd, names[0]) as fd:
        if len(names) == 1:
            yield fd
        else:
            with _directory_chain(fd, names[1:]) as innermost:
                yield innermost


@contextmanager
def _read_store(root: str, tenant_id: str) -> Iterator[tuple[int, int]]:
    """Open an existing store read-only: no-follow descriptors, no lock, no creation.

    The inspection views and the pre-publication ledger check only read, so
    they never open (or create) ``.publication.lock`` read-write and never
    contend with a publisher or a recovery. ``current.json`` is replaced by
    atomic rename, so an unlocked read sees either the old or the new pointer.
    """
    tenant = workflow._tenant(tenant_id)
    root_path = Path(root).expanduser()
    if ".." in root_path.parts:
        raise DomainPublicationError("Publication root cannot contain path traversal")
    root_path = root_path.absolute()
    # Plain nested ``with`` blocks own every descriptor: each is closed by its
    # own finally on every exit path (normal, exception, generator close).
    components = (root_path.anchor, *root_path.parts[1:], tenant)
    with (
        _directory_chain(None, components) as tenant_fd,
        _directory_fd(tenant_fd, "revisions") as revisions_fd,
    ):
        yield tenant_fd, revisions_fd


def _retained_revision_path(root: str, tenant: str, digest: str) -> str | None:
    """Path of a retained, receipt-verified revision, or ``None`` when absent."""
    try:
        with _read_store(root, tenant) as (_, revisions_fd):
            workflow._revision(revisions_fd, tenant, digest)
    except (OSError, DomainPublicationError):
        return None
    return str(Path(root).absolute() / tenant / "revisions" / digest / "spec.yaml")


def _current_pointer(root: str, tenant: str) -> str | None:
    try:
        with _read_store(root, tenant) as (tenant_fd, revisions_fd):
            return workflow._current(tenant_fd, revisions_fd, tenant)
    except FileNotFoundError:
        return None


def _already_effective(root: str, tenant: str, spec_bytes: bytes, args: argparse.Namespace) -> bool:
    """True when these exact bytes are current with exactly this review evidence.

    That publish is an idempotent retry: the publisher returns the existing
    immutable receipt and changes nothing, so it needs no fresh ledger read
    (and a ledger outage cannot block recovering a lost acknowledgement).
    """
    digest = hashlib.sha256(spec_bytes).hexdigest()
    try:
        with _read_store(root, tenant) as (tenant_fd, revisions_fd):
            if workflow._current(tenant_fd, revisions_fd, tenant) != digest:
                return False
            stored, receipt = workflow._revision(revisions_fd, tenant, digest)
    except (OSError, DomainPublicationError):
        return False
    return (
        stored == spec_bytes
        and receipt.get("reviewed_input_sha256") == args.reviewed_input_sha256
        and receipt.get("reviewed_by") == args.reviewed_by
        and receipt.get("approval_ref") == args.approval_ref
        and receipt.get("approval_batches") == list(args.approval_batch)
    )


async def _proposals(args: argparse.Namespace) -> dict[str, Any]:
    """Read-only operator view of audited proposals and their handoff inputs.

    Lists pending and approved ``schema_proposals`` rows through the existing
    ``pg_store`` queries. With ``--root`` it resolves each approved batch's
    recorded discovery digest to the retained published revision whose exact
    bytes ``materialize-approved --discovery-spec`` must be given, and reports
    the current effective pointer. Nothing here approves, materializes or
    publishes: the ledger is audit evidence, not effective YAML.
    """
    tenant = workflow._tenant(args.tenant)
    if args.domain != tenant:
        raise DomainPublicationError("Explicit domain must equal tenant_id")
    async with _audit_ledger():
        pending = await pg_store.get_pending_schema_proposals(tenant_id=tenant, domain=tenant)
        approved = await pg_store.get_approved_schema_proposals(tenant_id=tenant, domain=tenant)
    rows: list[dict[str, Any]] = []
    batches: dict[str, dict[str, Any]] = {}
    for record in [*pending, *approved]:
        try:
            pg_store.validate_schema_proposal_binding(record)
            owner_bound = True
        except ValueError:
            owner_bound = False
        row = {
            name: _jsonable(getattr(record, name, None))
            for name in (
                "batch_run_id",
                "node_label",
                "field_name",
                "field_type",
                "source",
                "fill_rate",
                "avg_confidence",
                "approval_status",
                "reviewed_by",
                "reviewed_at",
                "discovery_spec_sha256",
                "ownership_contract_version",
            )
        }
        row["owner_bound"] = owner_bound
        rows.append(row)
        if record.approval_status != "approved":
            continue
        batch = batches.setdefault(
            record.batch_run_id,
            {
                "batch_run_id": record.batch_run_id,
                "discovery_spec_sha256": set(),
                "node_labels": set(),
                "fields": [],
                "owner_bound": True,
            },
        )
        batch["discovery_spec_sha256"].add(record.discovery_spec_sha256)
        batch["node_labels"].add(record.node_label)
        batch["fields"].append(record.field_name)
        batch["owner_bound"] = batch["owner_bound"] and owner_bound
    approved_batches: list[dict[str, Any]] = []
    for batch in batches.values():
        digests = sorted(d for d in batch.pop("discovery_spec_sha256") if d is not None)
        batch["node_labels"] = sorted(n for n in batch.pop("node_labels") if n is not None)
        batch["discovery_spec_sha256"] = digests[0] if len(digests) == 1 else None
        batch["conflicting_discovery_digests"] = digests if len(digests) > 1 else []
        if args.root is not None:
            # null until one recorded digest resolves to a retained revision.
            batch["discovery_spec_path"] = (
                _retained_revision_path(args.root, tenant, batch["discovery_spec_sha256"])
                if batch["discovery_spec_sha256"] is not None
                else None
            )
        approved_batches.append(batch)
    result: dict[str, Any] = {
        "status": "audit_only_not_effective",
        "tenant_id": tenant,
        "pending_count": len(pending),
        "approved_count": len(approved),
        "proposals": rows,
        "approved_batches": approved_batches,
    }
    if args.root is not None:
        effective = _current_pointer(args.root, tenant)
        result["effective_sha256"] = effective
        # The base a new candidate must be materialized from, so the reviewed
        # candidate carries every change the CAS predecessor already holds.
        result["effective_spec_path"] = (
            _retained_revision_path(args.root, tenant, effective) if effective else None
        )
    return result


async def _verify_approval_batches(
    root: str, tenant_id: str, spec_bytes: bytes, batch_ids: list[str]
) -> None:
    """Refuse a receipt citing any batch the ledger does not approve for these bytes.

    ``publish`` records ``--approval-batch`` in the immutable receipt, so each
    cited batch must be durable approval evidence for this exact candidate:

    * it exists in ``schema_proposals`` with approved rows for tenant = domain;
      rejected, pending-only and never-recorded batches have none and refuse;
    * every approved row is owner-bound (contract version 1, recorded node and
      discovery digest), reviewed by a named reviewer at a timezone-aware time,
      and the batch names exactly one discovery digest;
    * that digest is a retained, receipt-verified revision of this tenant's
      store, so the approval was decided against bytes this store published;
    * each approved field is present in the reviewed bytes on its recorded
      owner node with its recorded type, so the receipt cannot cite a batch
      whose decision these bytes do not carry.

    Any failure raises before ``publish_effective_spec`` runs, so the store and
    ``current.json`` stay untouched. Publication without a cited batch (a base
    or hand-authored revision) stays bound by exact-byte review alone.
    """
    batches = workflow._batches(batch_ids)
    if not batches:
        return
    tenant = workflow._tenant(tenant_id)
    candidate, _ = workflow._native_bytes(spec_bytes, tenant)
    async with _audit_ledger():
        records = await pg_store.get_approved_schema_proposals(tenant_id=tenant, domain=tenant)
    owners: dict[str, dict[str, str]] = {}
    for node in candidate["ontology"]["nodes"]:
        owners[node["label"]] = {prop["name"]: prop["type"] for prop in node["properties"]}
    for batch in batches:
        rows = [
            record
            for record in records
            if record.batch_run_id == batch and record.approval_status == "approved"
        ]
        if not rows:
            raise DomainPublicationError(
                f"Approval batch {batch!r} has no approved ledger records for this tenant"
            )
        digests: set[str] = set()
        owned: list[tuple[str, Any]] = []
        for record in rows:
            if record.tenant_id != tenant or record.domain != tenant:
                raise DomainPublicationError(f"Approval batch {batch!r} has cross-tenant rows")
            try:
                node, digest = pg_store.validate_schema_proposal_binding(record)
            except ValueError as exc:
                raise DomainPublicationError(
                    f"Approval batch {batch!r} is not owner-bound: {exc}"
                ) from exc
            workflow._identity(record.reviewed_by, "audit reviewed_by")
            reviewed_at = record.reviewed_at
            if not isinstance(reviewed_at, datetime) or reviewed_at.tzinfo is None:
                raise DomainPublicationError(
                    f"Approval batch {batch!r} lacks a timezone-aware review timestamp"
                )
            digests.add(digest)
            owned.append((node, record))
        # Provenance first: the decision must have been made against bytes
        # this store published, before its content is compared.
        if len(digests) != 1:
            raise DomainPublicationError(
                f"Approval batch {batch!r} has conflicting discovery digests"
            )
        if _retained_revision_path(root, tenant, digests.pop()) is None:
            raise DomainPublicationError(
                f"Approval batch {batch!r} was discovered against bytes this store "
                "never published (stale or foreign discovery artifact)"
            )
        for node, record in owned:
            if owners.get(node, {}).get(record.field_name) != record.field_type:
                raise DomainPublicationError(
                    f"Approval batch {batch!r} field {(node, record.field_name)!r} is not "
                    "present with its approved type in the reviewed bytes"
                )


def _show_effective(args: argparse.Namespace) -> dict[str, Any]:
    """Reload the effective revision exactly as native consumers read it."""
    tenant = workflow._tenant(args.tenant)
    config = DomainYamlReader(args.root, require_published=True).load(tenant)
    return {
        "status": "effective_published_revision",
        "tenant_id": tenant,
        "version": config.version,
        "source_sha256": config.source_sha256,
        "approval_ref": config.approval_ref,
    }


def _review_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--reviewed-input-sha256", required=True, help="Digest of exact final reviewed YAML bytes"
    )
    parser.add_argument(
        "--reviewed-by",
        required=True,
        help="Who reviewed these bytes (not inferred): a named person, or 'the operator'",
    )
    parser.add_argument(
        "--approval-ref",
        required=True,
        help="Where the approval is recorded. For 'the operator': "
        "release-approval:<record>@<commit> sha256:<digest of the record at that commit>",
    )
    parser.add_argument(
        "--expected-previous-sha256", help="CAS prior hash; omit only for first publication"
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the offline CLI parser; no production service endpoints are added."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser(
        "scan-to-seed", help="CRM metadata to redacted report and PARTIAL seed draft"
    )
    scan.add_argument("--crm-metadata", required=True)
    scan.add_argument("--template", required=True, help="Complete native EIE template, not a seed")
    scan.add_argument("--tenant", required=True)
    scan.add_argument(
        "--source", required=True, help="Technical source identifier; never a credential or URL"
    )
    scan.add_argument("--seed-output", required=True)
    scan.add_argument("--report-output", required=True)

    materialize = commands.add_parser(
        "materialize-approved",
        help="Explicit approved audit rows to full candidate; NEVER publishes",
    )
    materialize.add_argument(
        "--base-spec", required=True, help="Complete native EIE base YAML, not partial seed"
    )
    materialize.add_argument("--tenant", required=True)
    materialize.add_argument("--domain", required=True, help="Explicit domain; must equal tenant")
    materialize.add_argument(
        "--node-label", help="Optional equality assertion over ALL selected recorded owners"
    )
    materialize.add_argument(
        "--discovery-spec",
        action="append",
        required=True,
        help="Exact original complete discovery YAML artifact; repeat for distinct digests",
    )
    materialize.add_argument(
        "--batch-run-id",
        action="append",
        default=[],
        help="Limit to selected approved audit batch(es)",
    )
    materialize.add_argument(
        "--allow-overwrite",
        action="store_true",
        help="Explicitly permit changing an existing field's type/source",
    )
    materialize.add_argument("--output", required=True)

    publish = commands.add_parser(
        "publish", help="Publish separately reviewed complete native byte artifact"
    )
    publish.add_argument(
        "--root", required=True, help="Operator-owned local publication store (not runtime mount)"
    )
    publish.add_argument("--tenant", required=True)
    publish.add_argument("--spec", required=True)
    publish.add_argument("--approval-batch", action="append", default=[])
    _review_options(publish)

    proposals = commands.add_parser(
        "proposals",
        help="Read-only audit view of pending/approved proposals and materialize handoff",
    )
    proposals.add_argument("--tenant", required=True)
    proposals.add_argument("--domain", required=True, help="Explicit domain; must equal tenant")
    proposals.add_argument(
        "--root",
        help="Operator publication store: resolve discovery digests to retained revisions",
    )

    show = commands.add_parser(
        "show-effective", help="Reload the published effective revision as native readers do"
    )
    show.add_argument("--root", required=True)
    show.add_argument("--tenant", required=True)

    rollback = commands.add_parser(
        "rollback", help="CAS restore existing approved bytes and original receipt"
    )
    rollback.add_argument("--root", required=True)
    rollback.add_argument("--tenant", required=True)
    rollback.add_argument("--sha256", required=True)
    rollback.add_argument("--expected-previous-sha256", required=True)
    return parser


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "scan-to-seed":
        metadata = json.loads(_read(args.crm_metadata))
        seed, report = workflow.scan_to_seed(
            metadata,
            _read(args.template),
            tenant_id=args.tenant,
            source_identifier=args.source,
        )
        if Path(args.seed_output).absolute() == Path(args.report_output).absolute():
            raise DomainPublicationError("Seed and report output paths must be distinct")
        _write(args.seed_output, yaml.safe_dump(seed, sort_keys=False, allow_unicode=True).encode())
        _write(args.report_output, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
        return {
            "status": "draft_only",
            "seed_output": args.seed_output,
            "report_output": args.report_output,
        }
    if args.command == "materialize-approved":
        discovery_specs: dict[str, bytes] = {}
        for path in args.discovery_spec:
            exact_bytes = _read(path)
            _, digest = workflow._native_bytes(exact_bytes, args.tenant)
            discovery_specs[digest] = exact_bytes
        keys: list[tuple[str, str]] = []
        base = _native(args.base_spec, args.tenant)
        async with _audit_ledger():
            candidate, batches = await workflow.materialize_audited_spec(
                base,
                tenant_id=args.tenant,
                domain=args.domain,
                node_label=args.node_label,
                batch_run_ids=args.batch_run_id,
                allow_overwrite=args.allow_overwrite,
                discovery_specs=discovery_specs,
                applied_field_keys=keys,
            )
        _write(args.output, candidate)
        return {
            "status": "candidate_only_requires_exact_byte_review",
            "output": args.output,
            "sha256": hashlib.sha256(candidate).hexdigest(),
            "applied_approval_batches": batches,
            "applied_field_keys": keys,
        }
    if args.command == "publish":
        spec_bytes = _read(args.spec)
        # Every cited batch must be approved ledger evidence for exactly these
        # bytes BEFORE publication writes anything (G03, CTO remediation #507).
        if not _already_effective(args.root, args.tenant, spec_bytes, args):
            await _verify_approval_batches(args.root, args.tenant, spec_bytes, args.approval_batch)
        receipt = workflow.publish_effective_spec(
            args.root,
            args.tenant,
            spec_bytes,
            reviewed_input_sha256=args.reviewed_input_sha256,
            reviewed_by=args.reviewed_by,
            approval_ref=args.approval_ref,
            approval_batches=args.approval_batch,
            expected_previous_sha256=args.expected_previous_sha256,
        )
        return {"status": "published_local_store_only", "receipt": receipt}
    if args.command == "proposals":
        return await _proposals(args)
    if args.command == "show-effective":
        return _show_effective(args)
    receipt = workflow.rollback_effective_spec(
        args.root,
        args.tenant,
        args.sha256,
        expected_previous_sha256=args.expected_previous_sha256,
    )
    return {"status": "restored_original_approved_revision", "receipt": receipt}


_STDOUT_ROUTING = threading.Lock()


def main(argv: list[str] | None = None) -> int:
    """Execute one explicitly requested offline operation, returning exit status."""
    # stdout carries exactly one JSON result line; library diagnostics (for
    # example pg_store's engine log lines) go to stderr. redirect_stdout swaps
    # the process-wide sys.stdout, so in-process callers take turns: each one
    # captures the real stdout and restores it before the next can redirect.
    with _STDOUT_ROUTING:
        # Parsed under the lock but outside the redirect, so --help and usage
        # output reach the real stdout/stderr even while another caller runs.
        args = build_parser().parse_args(argv)
        result_stream = sys.stdout
        try:
            with redirect_stdout(sys.stderr):
                result = asyncio.run(_run(args))
        except Exception as exc:
            # Avoid echoing CRM data, DB strings, credentials or response bodies.
            # Validation diagnostics are operator-safe; service failures are redacted.
            if isinstance(exc, (ValueError, OSError)):
                message = (
                    str(exc) if isinstance(exc, DomainPublicationError) else type(exc).__name__
                )
            else:
                message = f"{type(exc).__name__}: operation failed; no automatic publication/retry"
            sys.stderr.write(json.dumps({"status": "refused", "error": message}) + "\n")
            return 2
        result_stream.write(json.dumps(result, sort_keys=True) + "\n")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
