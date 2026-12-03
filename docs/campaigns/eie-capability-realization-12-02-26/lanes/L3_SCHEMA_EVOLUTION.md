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

## Evidence

Base `origin/main` `9804a49`. Authority: coding-agent projection `l9.projection/coding-agent-execution@1` (source class `l9.source/authority-model@1`, bundle `f8e44d1536cb`, ADMITTED_AND_CURRENT). It requires that an approval bind the exact candidate digest, that a changed candidate need a new decision, and that unknown stay unknown. G02, G03 and G04 test exactly these requirements.

### Demonstrated missing steps (closed)

1. **The operator CLI never bound the audit ledger.** `pg_store.get_session` needs `init_engine`, which only API startup called. On `9804a49`, `python -m scripts.domain_spec_operator materialize-approved …` against a reachable database returns `{"status": "refused", "error": "RuntimeError: operation failed; no automatic publication/retry"}`, exit 2 (reproduced locally against PostgreSQL 16). Fix: `_audit_ledger` binds `DATABASE_URL` for one command and then releases it (`scripts/domain_spec_operator.py:69`). It reuses an engine the caller already bound, and never echoes the URL.
2. **No proposal visibility or handoff in the CLI.** The new `proposals` command (`scripts/domain_spec_operator.py:116`) is read-only. It lists the pending and approved ledger rows through the existing `pg_store` queries. With `--root`, it resolves each approved batch's discovery digest to the retained, receipt-verified revision path that `materialize-approved --discovery-spec` needs, and it reports the current pointer for the publish CAS.
3. **No reader-reload step in the CLI.** `show-effective` (`scripts/domain_spec_operator.py:199`) reloads through `DomainYamlReader(require_published=True)` and never falls back.
4. **stdout cleanliness.** Once the ledger is bound, `pg_store` log lines would share stdout. `main` now sends library diagnostics to stderr, so stdout stays exactly one JSON line. Because `redirect_stdout` swaps the process-wide `sys.stdout`, in-process callers take turns under one lock. Codex review finding: without the lock, `test_concurrent_in_process_calls_keep_stdout_routing` fails in 3 of 3 runs. This is the contract the existing `test_operator_optional_label_and_exact_discovery_source_inputs` parses.

No change was made to `app/api/v1/converge.py`, `app/core/auth.py`, `app/services/workers/schema_promotion_worker.py` or `app/services/chassis_handlers.py`. No database schema, migration, route or approval authority was added. `app/services/domain_spec_workflow.py` is unchanged because it needed no new step.

### Acceptance map

| Gate | Test | Proof |
|---|---|---|
| G01 | `tests/integration/test_schema_evolution_flow_pg.py:189` | real `GET /v1/converge/proposals/alpha` yields the owner-bound proposal; reader `source_sha256`/`raw_spec`, `current.json` and the ledger are unchanged |
| G02 | `tests/integration/test_schema_evolution_flow_pg.py:392` | real `POST /v1/converge/{run}/approve` (EIE-SEC-03 posture `test`, unpatched): wrong node 422; wrong owner, wrong digest and wrong domain (alpha artifact under beta) 409; store tree byte-identical, zero ledger rows, run still `HUMAN_HOLD` |
| G03 | `tests/integration/test_schema_evolution_flow_pg.py` `test_rejected_or_stale_approval_never_materializes_or_publishes`, `test_publish_refuses_a_receipt_citing_unapproved_ledger_evidence`, and the end-to-end test for the stale review digest | **Materialize:** an all-rejected batch refuses ("no approved audit records"), and so do changed discovery bytes. **Publish** checks every cited `--approval-batch` against the ledger before writing (`_verify_approval_batches`, added after the CTO audit failed `847e3f2`). It refuses a rejected batch, a never-recorded batch, a stale batch (discovered against bytes the store never published), and an approved batch whose fields the reviewed bytes do not carry. Publish also refuses a non-exact review digest and a stale `--expected-previous-sha256`. The store tree is byte-identical after every refusal. |
| G04 | `tests/integration/test_schema_evolution_flow_pg.py:189` | `revisions/<sha>/` holds exactly `spec.yaml` and `receipt.json`; spec bytes equal the reviewed candidate; `sha256 == reviewed_input_sha256`; reviewer, reference, predecessor and batch are present |
| G05 | `tests/integration/test_schema_evolution_flow_pg.py:494` | two concurrent operator subprocesses running `publish` from one predecessor exit `[0, 2]`; the pointer names the winner; the loser's refusal names the Compare-and-swap; no loser revision is installed |
| G06 | `tests/integration/test_schema_evolution_flow_pg.py:189` | `show-effective`, `DomainYamlReader(require_published=True)` and the `EffectiveDomainRegistry` view serve the exact published bytes; a seeded approved-but-unpublished PostgreSQL batch changes nothing |
| G07 | `tests/integration/test_schema_evolution_flow_pg.py:189` | CLI `rollback` returns the base revision's original receipt, field for field; the reader serves the base bytes |
| G08 | `tests/unit/test_schema_evolution_holds.py:92`, `:144` | the worker, driven directly against a temp KB root, promotes into that root only; the published root is byte- and mtime-identical; nothing in `app/` or `scripts/` constructs the worker |
| G09 | `tests/unit/test_schema_evolution_holds.py:174` | reply keys are exactly `status`, `tenant_id`, `field_count` and `packet_id`; injected approval and publication keys are not reflected; ledger and workflow writers are never reached |
| Real-PG replay | `tests/integration/test_schema_evolution_flow_pg.py`, including `:537` | the whole flow runs on disposable PostgreSQL and a disposable temp root; a standalone CLI subprocess binds the ledger itself |
| CLI view | `tests/unit/test_domain_spec_operator_visibility.py` | offline shape of `proposals` (legacy rows marked unbound, unretained digest reported as `null`, domain ≠ tenant refused) and `show-effective` (no fallback) |

`schema-proposal` handler disposition: **acknowledgement-only**, as the runbook HOLD at `docs/runbooks/native-domain-publication.md:140` states. G09 proves that it never claims approval or publication. Making it persist proposals would require editing the excluded `chassis_handlers.py`, and this lane does not need that: owner-bound discovery and approval already reach the ledger through `/v1/converge`. So no CTO-QUESTION was raised.

### Local runs

Measured revision: `dfc3fbd`, which is the G03 publish fix. Later commits change tests and docs, the CLI's read-only paths, and one `publish` behaviour in `ac76c1a`: an identical retry of an already-effective revision skips the ledger read and returns the existing receipt. Each commit message records its own re-run. The PR's CI checks at its head are authoritative for the current head. Current-head validation counts as pending until those checks report.

- `make check` at `dfc3fbd`: ruff, ruff format, the T20 print ban and strict mypy all PASS.
- `make test-fast` at `dfc3fbd`: 4728 tests, 4725 passed, 3 skipped.
- `pytest tests/integration/*_pg.py -p no:xdist` (the CI pg-integration invocation, with `EIE_REQUIRE_INTEGRATION=1`) against a disposable local PostgreSQL 16: 90 passed at `dfc3fbd`, and 93 at `ea7f6cd` once the auditor's two tests were added.
- Semgrep with the repository's `.semgrep/` rules and `--error`: rc 0 at `dfc3fbd`.
- Integration tests across lanes belong to the CTO and were not run here.
