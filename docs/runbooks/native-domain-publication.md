# Native EIE domain publication — local operator runbook

**Scope:** source-only implementation and isolated local rehearsal. This runbook does not authorize production promotion, deployment, mounts, push, PR, merge, issue mutation, or changes to CEG graph semantics. Real approver identities and actual platform mount behavior remain operator-supplied; test fixture reviewer strings are not production approvals.

## Authority and responsibility

The complete, immutable **published EIE YAML** is the sole effective domain authority. PostgreSQL `schema_proposals` is a durable decision audit, not a runtime spec store. Native consumers use the same published reader view and do not replay database approvals onto published bytes. A database outage cannot cause fallback to a seed, baked pack, or independently replayed registry revision.

EIE owns enrichment fields, enrichment hints, inference rules/provenance and resolution hints. ADR-010 prohibits EIE from generating or applying CEG match gates or ranking/scoring proposals. The existing `schema_proposer` still discovers evidence fields and applies explicitly approved field additions. Gate/scoring proposal classes remain for compatibility with historical audit data, but generated/reconstructed native proposal sets contain no ranking changes and application ignores such payloads.

CEG retains its own native schema, version and SHA-256. EIE and CEG YAML must **not** be made byte-identical or forced to share versions. Publication here touches the EIE store only; an independently validated compatible-pair record must bind the two separate artifact digests and the shared sync vocabulary before any separately authorized coordinated release. No compiler, compiler receipt, new Gate action or new production HTTP route is required.

## Layout and admission

```text
<operator-eie-root>/<tenant>/
  .publication.lock
  current.json
  revisions/
    <sha256>/
      spec.yaml
      receipt.json
```

`current.json` is `{ "schema": "eie.domain-current/v1", "sha256": "<64 lowercase hex>" }`. A receipt declares `schema: eie.domain-approval/v1`, `tenant_id`, `version`, `sha256`, `reviewed_input_sha256`, `reviewed_by`, `approval_ref`, timezone-aware `reviewed_at`, `previous_sha256` (null initially), and `approval_batches`.

The reviewed input hash must equal the SHA-256 of the **exact final spec bytes**. Neither a digest of the seed/base, nor a hash computed before applying approved field additions, is valid review evidence. Changing whitespace, fields, comments or serialization after review requires reviewing the changed bytes and supplying their new digest. The reviewer and approval reference are explicit caller inputs; the program never invents either, and an approval reference is evidence linkage, not authentication or a cryptographic signature.

Native validation is delegated to `app.engines.domain_yaml_reader.validate_native_spec`. Publication additionally refuses seed/draft markers, external inference-rule references, unbound or malformed review evidence, symlinks at every root/ancestor/tenant/revision/file boundary, path traversal, hardlinked sidecar/spec files, malformed/duplicate-key JSON, and artifacts exceeding native reader size limits. Published inference rules must be inline in the reviewed YAML, because revision content is exactly `spec.yaml` and `receipt.json`.

All publication operations use no-follow, directory-relative descriptors. Cooperating publishers serialize with a tenant lock, validate prior state, write and fsync both revision files in a staging directory, atomically install the whole revision, fsync its parent, then atomically replace and fsync `current.json`. Revision files are read-only and revisions are retained. Read-only permissions and hashes are defense-in-depth, **not** protection against an operator/root account that can rewrite the store; supply access controls and read-only runtime delivery separately.

## 1. Scan CRM metadata to a partial seed

Run from the repository using its existing Python 3.12 environment:

```bash
.venv/bin/python -m scripts.domain_spec_operator --help
.venv/bin/python -m scripts.domain_spec_operator scan-to-seed \
  --crm-metadata /absolute/operator/crm-fields.json \
  --template /absolute/operator/complete-eie-template.yaml \
  --tenant "$L9_TENANT_ID" \
  --source "$L9_SOURCE_IDENTIFIER" \
  --seed-output /absolute/operator/review/seed.yaml \
  --report-output /absolute/operator/review/scan.json
```

Metadata is a JSON field list or `{ "fields": [...] }`. Each entry requires technical `name`; optional `field_type` (or `type`) and `source_resource` are accepted. CRM record values and descriptions are deliberately not copied into the redacted evidence. Use a technical source identifier, never a token, credential-bearing URL, private record, or connection string.

The workflow reuses `scan_crm_fields` and `generate_seed_yaml`; it does not replace their engines. The native template can have a different tenant/vertical identifier; that identifier and its digest/version are provenance only. The seed's identity is the explicit tenant. Report JSON records tenant, source, template SHA-256, template version, timestamp, matched, unmapped, missing and ambiguous names. Normalization collisions are withheld and reported as ambiguous rather than accepted from a last-wins lookup. Incompatible source/domain field types are visible in `type_compatible` and need operator resolution.

The output seed is intentionally partial (`0.1.0-seed`, `draft_only: true`). It is **not** a complete native spec and cannot be activated. Output files must be new, distinct, nonsymlink files; existing output files are not overwritten. Review technical field names carefully, since names/provenance are not record-value redaction.

## 2. Complete native authoring and review field decisions

A domain owner supplies a complete EIE-native base with explicit top-level `name` and semantic `version`, list-shaped node/property declarations, required field meaning, reviewed enrichment hints, inline inference rules with provenance, resolution policy, and required shared sync references. Do not merely rename a seed's version or guess the first ontology node. Multi-node field application requires `node_label`; existing property definitions cannot change unless `allow_overwrite=True` is explicitly supplied. Allowed updates preserve unrelated property metadata, hints, rules and resolution sections.

The existing proposer produces discovery evidence. Approve/reject decisions must name proposed canonical fields explicitly. Undecided fields are not applied. Duplicate/conflicting decisions, duplicate field proposals and approvals of nonexistent/noncanonical fields are refused. HTTP approvals remain audit-only with `awaiting_operator_publication`; an HTTP acknowledgement is not activation.

Two supported offline paths follow.

### Existing HTTP-audited approvals: materialize only

```bash
.venv/bin/python -m scripts.domain_spec_operator materialize-approved \
  --base-spec /absolute/operator/complete-eie-base.yaml \
  --tenant "$L9_TENANT_ID" --domain "$L9_TENANT_ID" \
  --node-label "$L9_TARGET_NODE_LABEL" \
  --batch-run-id "$L9_APPROVAL_BATCH_ID" \
  --output /absolute/operator/review/materialized.yaml
```

The command uses existing `pg_store.get_approved_schema_proposals(tenant_id, domain)`. Domain must explicitly equal tenant; node target is required. Repeat `--batch-run-id` for selected approved batches, or omit it to inspect all approved rows. Review timestamps and names must be present, identities must match, and rejected/pending rows are not used. A selected nonexistent/nonapproved batch is refused. Already-present same-type fields are skipped without another version bump, preventing double replay. Existing conflicting types fail unless `--allow-overwrite` is explicitly passed. This command only creates a candidate; it does **not** publish or fabricate a full-artifact approval. Source audit review names are not substituted for separate exact-byte publication review.

### Library seam: materialize, review exact bytes, durable audit then publish

```python
candidate_bytes = materialize_approved_spec(
    complete_base, proposals, explicit_decisions,
    tenant_id=tenant, node_label=target_node,
)
# A real reviewer, never an agent, reviews these final bytes and supplies review evidence.
receipt = await approve_and_publish(
    operator_root, tenant, complete_base, proposals, explicit_decisions,
    node_label=target_node,
    batch_run_id=explicit_batch_id,
    reviewed_input_sha256=reviewed_final_candidate_digest,
    reviewed_by=explicit_reviewer,
    approval_ref=explicit_evidence_reference,
    expected_previous_sha256=observed_previous_digest,
)
```

`approve_and_publish` verifies the final materialized candidate and exact reviewed digest **before** database persistence. It persists every explicitly decided proposal (including rejection audit, excluding undecided fields) via the existing `persist_schema_proposal_batch` transaction, with no gate/scoring audit payload. Only after that call completes may publication occur. A failed audit prevents publication. An all-rejected/no-applied decision set may be audited but returns `None` and never changes the pointer. There is no new database schema, migration or approval authority.

## 3. Publish a separately reviewed full artifact

The operator reviews `/absolute/operator/review/materialized.yaml` and obtains an actual review and its evidence reference. Two forms are accepted:

| `--reviewed-by` | `--approval-ref` |
|---|---|
| `the operator`, when the name must not stand in this public repository | `release-approval:<record>@<commit> sha256:<digest>`: the private record of the approval, the full commit it was read at, and the digest of the record at that commit. Anything else is refused |
| a named person who agrees to stand in the public history | where the approval can be read |

The command checks the form, not the record. Whether the record exists, holds the reviewer's words and names these exact bytes, only a person with access to it can check. That is done before the pull request with the publication is merged. An agent never approves in its own name, and the command cannot tell who runs it.

Compute the digest of the final unchanged file:

```bash
sha256sum /absolute/operator/review/materialized.yaml
.venv/bin/python -m scripts.domain_spec_operator publish \
  --root /absolute/operator/isolated-eie-store \
  --tenant "$L9_TENANT_ID" \
  --spec /absolute/operator/review/materialized.yaml \
  --reviewed-input-sha256 "$L9_REVIEWED_FINAL_SHA256" \
  --reviewed-by "$L9_REVIEWER" \
  --approval-ref "$L9_APPROVAL_REFERENCE" \
  --approval-batch "$L9_APPROVAL_BATCH_ID" \
  --expected-previous-sha256 "$L9_OBSERVED_PREVIOUS_SHA256"
```

For first publication only, omit `--expected-previous-sha256`: `None` means the store must have no current pointer. For an update, the prior digest is mandatory in practice: absence refuses any existing current revision. Exact duplicate current publication with matching original review evidence is safely idempotent and returns the original receipt. Conflicting reviewer/reference/batch evidence cannot rewrite an existing receipt. The publisher never promotes a draft or deploys/mounts anything.

After isolated publication, a fresh `DomainYamlReader(root, require_published=True).load(tenant)` must expose the expected `version`, `source_sha256`, `approval_ref` and preserved `raw_spec`. The effective registry, enrichment handlers and packet router should agree on that published revision; database rows are not added again. This is local filesystem proof, not production-mount authorization.

### The store a release serves

A released EIE reads the folder `domains/` of this repository: `Dockerfile.prod` copies it into the image, and `.l9/deployment.yaml` mounts no other store. So a publication that is meant to be served has three steps:

1. Run `publish` with `--root domains` in a clone of this repository, on a branch from current `main`.
2. Bring the files it wrote under `domains/<tenant>/` to `main` through a pull request. The receipt becomes part of the public history, so a name that must stay private does not belong in it.
3. Release EIE. Until then nothing is served. The release is authorized separately.

For a tenant that was never published before:

- Look for tests that state which tenants are published. They have to change before or together with the publication. Run the unit and contract tests with the new folder in place first.
- `rollback` cannot undo the publication, because there is no earlier revision. Before a release, close or revert the pull request. After it, go back to the EIE release before it, or revert and release again.

## 4. Failure recovery and provenance-preserving rollback

On stale CAS, do not replace the expected hash blindly. Inspect the changed effective spec, reconcile the competing change, materialize a new candidate and obtain review of its final bytes. The previous pointer remains unchanged when validation or revision installation fails. A failure after a complete revision is installed but before pointer replacement can leave a detached approved revision; retrying the identical reviewed bytes with original evidence safely reuses it. Partial staging directories are never effective and normal failures clean them up. An abrupt process/power failure may leave hidden staging files; do not activate them or delete approved history.

Filesystem and database transactions cannot be one distributed atomic transaction. If publication fails after the audit commit, audit evidence may exist while the prior YAML remains effective. That is intentional: DB is audit only. Retry the same reviewed candidate/batch after inspecting current state. A directory fsync failure after pointer replacement can make completion/durability uncertain; inspect the pointer and reader result, then perform an idempotent retry rather than declaring rollback or success from the exception alone.

Rollback takes **existing** approved revision bytes and the **original** receipt, with no new reviewer, reference or timestamp:

```bash
.venv/bin/python -m scripts.domain_spec_operator rollback \
  --root /absolute/operator/isolated-eie-store \
  --tenant "$L9_TENANT_ID" \
  --sha256 "$L9_PREVIOUS_APPROVED_SHA256" \
  --expected-previous-sha256 "$L9_OBSERVED_CURRENT_SHA256"
```

Tampered/missing target bytes or receipt and stale expected pointer fail closed. No new approval is synthesized. This EIE-only rollback must be paired with compatible CEG rollback/revalidation before any separately authorized coordinated release; restoring just one artifact is not proof that shared sync vocabulary still matches.

## Separate writer/action inventory and explicit holds

| Existing surface | Observed reachability / behavior | Native lifecycle disposition |
|---|---|---|
| `app/services/workers/schema_promotion_worker.py::SchemaPromotionWorker` | Exported by worker/services packages; no constructor/start wiring found in `app/` or `scripts/`. If started externally, Redis `schema.field.discovered` thresholds write `config/domain_kb/<domain>/schema.yaml`, retain sample values, and emit `schema.field.promoted`. | **HOLD outside effective-spec supply chain.** A mutable threshold-only KB writer lacks explicit named artifact approval, native validation, exact digest, receipt and CAS. Do not point it at the published root, interpret its event as approval, or wire it into publication. The worker file is unchanged; this runbook does not disable an independently deployed instance or claim a deployment inventory was inspected. |
| `app/services/chassis_handlers.py::handle_schema_proposal` / SDK `schema-proposal` | Supplemental registration acknowledges `status: received`, tenant and field count only. It does not persist audit rows, review, validate or publish. | **Acknowledgement-only/no-op for approval and publication.** Do not treat receipt of this action as durable decision evidence. Existing explicit audit APIs plus this offline workflow remain the path; no new production route is introduced. |
| PostgreSQL approved records | Existing transactional audit and offline candidate materialization. | **Audit only.** Native runtime must not replay them after loading the complete published spec. |

These holds reconcile ownership rather than deleting discovery, scanner/seed, durable audit, existing actions or a separately scoped KB workflow.

The `schema-proposal` acknowledgement-only disposition is pinned by `tests/unit/test_schema_evolution_holds.py`: its reply carries only `status: received`, the packet tenant, the field count and the packet id, never an approval or publication status, and it reaches neither the audit ledger nor the publication workflow. The same file drives `SchemaPromotionWorker` against a temporary KB root and proves the published root stays byte-identical and that nothing in `app/` or `scripts/` constructs the worker.

## 5. Proposal visibility, handoff and reader reload

The whole lifecycle uses existing surfaces only. Each step below names the one that owns it.

| Step | Surface | Effect on the effective spec |
|---|---|---|
| Discovery | `GET /v1/converge/proposals/{domain}` (held, owner-bound runs) | none |
| Explicit decision | `POST /v1/converge/{run_id}/approve` with a named `reviewed_by` | none; `awaiting_operator_publication`, rows in `schema_proposals` |
| Visibility and handoff | `domain_spec_operator proposals` | none; read-only |
| Materialization | `domain_spec_operator materialize-approved` | none; a candidate file only |
| Exact-byte review | the reviewer over the candidate's SHA-256 | none |
| Publication | `domain_spec_operator publish` | the `current.json` CAS moves |
| Reader reload | `domain_spec_operator show-effective` | none; read-only |
| Rollback | `domain_spec_operator rollback` | the `current.json` CAS restores |

Both HTTP routes keep EIE-SEC-03: they answer only when `L9_ENVIRONMENT` is `local`, `dev` or `test`, and 403 elsewhere. An approval binds tenant = domain, the run's recorded owner node and its discovery digest. If the decision names a node that is not the recorded owner, the route returns 422. A run whose owner is absent from the effective spec, whose digest is not the effective revision, or whose artifact belongs to another tenant gets 409. None of these refusals writes a ledger row or touches the store.

The ledger commands (`proposals`, `materialize-approved`) bind the existing audit ledger from `DATABASE_URL` for the duration of one command and release it afterwards. The URL is never echoed. Before this binding the CLI had no API startup to call `pg_store.init_engine`, so every ledger command was refused with `RuntimeError: operation failed`. stdout carries exactly one JSON result line; library diagnostics go to stderr.

```bash
DATABASE_URL="$L9_AUDIT_DATABASE_URL" .venv/bin/python -m scripts.domain_spec_operator proposals \
  --tenant "$L9_TENANT_ID" --domain "$L9_TENANT_ID" \
  --root /absolute/operator/isolated-eie-store
```

The result's status is `audit_only_not_effective`. It lists pending and approved rows with owner, discovery digest, reviewer and `owner_bound`. Rejected decisions stay in the ledger, but no existing query lists them. `approved_batches` groups the approved rows by `batch_run_id`. With `--root`, each batch's `discovery_spec_path` names the retained, receipt-verified published revision whose exact bytes the batch was discovered against. Pass that path to `materialize-approved --discovery-spec` and the batch id to `--batch-run-id`. `effective_sha256` is the current pointer, which is the `--expected-previous-sha256` to publish against. `effective_spec_path` is that revision's retained `spec.yaml`, and it is the required `--base-spec` for the handoff. The publish CAS checks only that the pointer has not moved. It cannot see which base a candidate was built from, so a candidate materialized from any other base would silently drop changes the current revision holds. If an operator deliberately uses a different base, the named reviewer must confirm that the candidate keeps every change in the `effective_sha256` revision before publishing. A `null` path means the discovery bytes are not retained in this store, and materialization will refuse them. A batch with `owner_bound: false` is legacy-unbound and is refused as well.

`publish` verifies every `--approval-batch` against the ledger before it writes anything, because the batch id is recorded in the immutable receipt. Each cited batch must meet all of these:

- it has approved, owner-bound rows for tenant = domain, so a rejected, pending-only or never-recorded batch is refused;
- every row has a named reviewer and a timezone-aware review time;
- the batch names exactly one discovery digest, and that digest is a retained, receipt-verified revision of this store, so a batch discovered against bytes the store never published is refused as stale;
- every approved field is present, with its approved type and on its recorded owner node, in the exact bytes being published.

Any failure refuses before the store or `current.json` changes. A publication that cites no batch (a base or hand-authored revision) is bound by exact-byte review alone. The check needs `DATABASE_URL` only when a batch is cited. An identical retry of an already-effective revision skips the ledger read: the same exact bytes, already current, with the same reviewer, reference, digest and batches. The publisher only returns the existing receipt for that case, so a lost acknowledgement stays recoverable during a ledger outage. "Retained" means installed with a valid receipt, not that the revision was ever effective. A revision whose pointer replacement failed is retained, so the check does not prove activation. The converge approval route separately binds the effective discovery digest.

`proposals` and `show-effective` only read. They open the store with no-follow descriptors and never take, or create, `.publication.lock`. The same applies to the pre-publication ledger check. `proposals` reads its pending and approved rows in two separate queries, so a decision committed between them can show one proposal in both states. Its output is a handoff aid, not a point-in-time audit record. Materialization and publication re-read the approved ledger themselves.

After `publish`, reload exactly as native consumers do:

```bash
.venv/bin/python -m scripts.domain_spec_operator show-effective \
  --root /absolute/operator/isolated-eie-store --tenant "$L9_TENANT_ID"
```

It reports `version`, `source_sha256` and `approval_ref` from `DomainYamlReader(root, require_published=True)`. A missing or corrupt publication is refused and never falls back. Database rows play no part in it: an approved batch that nobody published does not change the reader's result.

**Reader-consumption evidence.** `tests/integration/test_schema_evolution_flow_pg.py` replays this table end to end on a real disposable PostgreSQL and a disposable temp root. It runs the real converge routers over an `EffectiveDomainRegistry`, the real `schema_proposals` ledger, and the CLI. It proves that:

- the published bytes and receipt equal the reviewed candidate;
- the reader and the registry view serve those exact bytes;
- seeded unpublished approvals change nothing;
- CLI rollback restores the prior revision and its original receipt;
- two publishers with the same predecessor produce exactly one winner;
- every wrong owner, domain, node or digest approval leaves the store byte-identical;
- rejected or stale approvals and stale pointers refuse to materialize or publish;
- a standalone CLI process binds the ledger itself.

## Validation and residual limits

Use narrow diagnostics without bypassing the repository's mandatory full release gates:

```bash
.venv/bin/pytest tests/unit/test_native_domain_workflow.py \
  tests/unit/test_domain_spec_operator_visibility.py \
  tests/unit/test_schema_evolution_holds.py \
  tests/integration/test_native_domain_publication.py \
  tests/test_schema_proposer.py \
  tests/contracts/tier2/test_schema_proposer_behavioral.py --no-cov -q
.venv/bin/ruff check app/services/domain_spec_workflow.py \
  scripts/domain_spec_operator.py app/engines/convergence/schema_proposer.py \
  tests/unit/test_native_domain_workflow.py tests/integration/test_native_domain_publication.py
```

The real-PostgreSQL replay needs a disposable database it may drop and recreate: `EIE_TEST_DATABASE_URL=postgresql+asyncpg://... .venv/bin/pytest tests/integration/test_schema_evolution_flow_pg.py --no-cov -q`. CI runs it in the `pg-integration` job with every other `tests/integration/*_pg.py`.

The other tests exercise isolated local stores and mocked PostgreSQL audit seams: exact review digest, first/update CAS, concurrent writers, idempotent retry, partial failure, retained history, original-receipt rollback, tamper, symlinks, seed refusal, redaction/ambiguity, explicit targets, preserved hints/rules/resolution and rejected/undecided fields. They are not proof of operator authorization, real production read-only mounts, cryptographic authenticity or a live release. No commit is authorized by narrow diagnostics; repository mandatory gates remain the parent/operator's responsibility before any future authorized commit.
