# L3 Governed schema evolution completion

Campaign: `eie-capability-realization` · Lane: L3 · EIE capability 5 (Complete, operator decision D8).

## Objective

Complete the full flow: discovery → explicit decision → materialization → exact-byte review → publication → reader reload, using the existing native operator workflow.

What stays fixed:

- Exact-byte reviewed native publication stays the sole effective-spec path.
- The Redis `SchemaPromotionWorker` is never enabled.
- The proposal DB stays audit-only.
- No production approval API is invented.
- No widened API on `app/api/v1/converge.py`.

Two gaps to close:

- **The real-PostgreSQL replay.** The runbook says its tests mock the PostgreSQL audit seam.
- **Proposal visibility and handoff.** These come from the existing operator CLI and runbook.

The `schema-proposal` packet handler acknowledges a proposal without persisting it. Do not edit `chassis_handlers.py`, which is excluded. Instead, prove G09 (its reply never carries approval or publication status) and record in the evidence that the handler is ack-only, citing the runbook HOLD. If closing it genuinely requires that file, raise a CTO-QUESTION.

Do no hierarchical-synthesis work.

## Acceptance

- G01: discovery producing a proposal leaves the reader's output unchanged.
- G02: approval with the wrong owner, domain, node or digest is refused (409 or 422), and `current.json` is unchanged.
- G03: a rejected or stale approval makes `materialize` and `publish` refuse, and the pointer is unchanged.
- G04: on a disposable temp publication root, the published spec bytes and receipt digest match the reviewed artifact, and the reviewer and reference are present.
- G05: two publishers with the same predecessor: exactly one wins, and the other fails the `current.json` CAS.
- G06: `DomainYamlReader(require_published=True)` over the temp root reads the exact published bytes, and seeded PostgreSQL audit rows do not change the result.
- G07: rollback through `scripts/domain_spec_operator.py rollback` restores the prior revision.
- G08: `SchemaPromotionWorker` driven against a temp KB root leaves the effective native root untouched.
- G09: a `handle_schema_proposal` reply never carries approval or publication status.
- The whole flow replays end to end against real disposable PostgreSQL (a new `tests/integration/*_pg.py`) and a disposable temp root.
- `make test-fast` and `make check` pass, and the pg-integration job passes, at the PR's head.

## Preserved contracts

- EIE-SEC-03: direct access only in local, dev and test.
- Approval binds owner, tenant, domain, node and digest, plus a named reviewer and reference.
- The proposal DB is audit-only.
- A revision is exactly `spec.yaml` plus `receipt.json`.
- `current.json` CAS via `expected_previous_sha256`.
- The reader never falls back.
- The runbook HOLDs at lines 139-141 (`docs/runbooks/native-domain-publication.md`).
