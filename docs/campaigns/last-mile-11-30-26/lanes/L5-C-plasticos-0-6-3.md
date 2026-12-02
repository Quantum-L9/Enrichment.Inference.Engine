# Lane L5-C — PlasticOS 0.6.3 full mode

- Implements: M-CTX-1, M-CTX-2, M-F11, M-A1.1, M-FROZEN-V1, M-APPROVE
  ([`../DECISIONS.md`](../DECISIONS.md))
- PR: not published. Local branch `l5/c-plasticos-0-6-3` at `020216d` in the
  lane agent's container.
- Gate: received 2026-12-01: `GATE eie-l5-C a39b1b65ffd9`
  (CEG #604 merged; that commit is CEG `main`).
- Gate update 2026-12-01 ~08:05Z: `GATE eie-l5-C 296082d69f7c` (CEG main after
  #612, which declares `Facility.line_provenance`, and #611); the lane re-pins
  to it and owns N-1 (M-GATE-C2, M-N1-OWNED).
- Write-path addition (M-L5C-PIN): one line in
  `tests/contracts/test_native_yaml_integrity.py` adds the pair record to the
  allowed set of `test_ceg_revision_is_the_single_pin`.
- Merge method: squash. Merges last.

## Objective

Switch PlasticOS to full mode against current CEG `main`, so the pair check
passes and EIE sends only `enriched` values and lines.

## Scope

- New PlasticOS revision 0.6.3 through `python -m scripts.domain_spec_operator`
  (materialize, publish with `approval_ref` naming CTO DIRECTIVE eie-l5-01 and
  the operator's "approve all"); `domains/plasticos/current.json` and the
  sample `domains/plasticos/spec.yaml` move to it.
- The spec mirrors the CEG pack for every Facility row property EIE sends:
  `sync_version: int`; `line_provenance` enum `[observed, enriched]`; item
  `provenance` enum on `processed_polymers`; childsync `edgeidentity: line_id`
  and `edgeproperties` as CEG declares them; `X_provenance` companions.
- `syncobserved: false` on every governed Facility property (M-F11).
- Refresh `tests/fixtures/ceg/plasticos.spec.yaml` and its provenance JSON,
  and `tests/contracts/ceg_revision.py`, to the gated CEG `main` commit.
- New pair record via `scripts/check_domain_compatibility.py`, committed at
  `tests/fixtures/ceg/plasticos.pair.json`: the compatibility verdict passes
  (rule set `eie-ceg-sync/v2`, EIE 0.6.3). Here "pass" means the compatibility
  verdict only. Until CEG ships a reviewed approval receipt for its PlasticOS
  design pack (an operator act, CEG-REVIEWED-RECEIPT), the script exits 2 with
  approvals Unknown and the record is diagnostic, not release-ready; the PR
  says so plainly.

## Exclusive write paths

- `domains/plasticos/**`
- `tests/fixtures/ceg/**`
- `tests/contracts/ceg_revision.py`
- the pair record location used by `scripts/check_domain_compatibility.py`
- PlasticOS-bound F11 pinning tests:
  `tests/unit/test_eie_native_e4_typed_evidence.py` (T13, T14),
  `tests/unit/test_eie_native_e5_generic_projection.py` (S07, S12, G10), and
  any other test pinning 0.6.2, each named in the PR
- the status block of `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` only, which
  `test_audit_provenance_status.py` forces to change with 0.6.3 (M-L5C-DOC)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Every facility row EIE sends carries `line_provenance: "enriched"`.
- Every `processed_polymers` item carries `provenance: "enriched"` and
  `line_id` = profile id.
- No row carries any `*_provenance: "observed"` (A1.1 refusal rule).
- An Odoo profile list arriving only in the request entity is never sent.
- The synthneutral tenant is unchanged and keeps F11 behaviour.
- `converge_graph_sync_enabled` off → unchanged.
- Graph-sync packet `provenance.original_source_node == "enrichment-engine"`.
- Finding N-1 resolved: all five cross-engine tests pass against the gated CEG
  `main` with `CEG_REPO` and `CEG_PYTHON` set, not skipped.
- F11 pinning tests updated, never deleted; the PlasticOS-only F11 reversal is
  stated in the PR body.
- `make check` green; CI green.

## Dependencies

L5-A, L5-A2, L5-B, L5-D merged; CEG #604 merged (GATE).

## Amendment 2026-12-02 — ENRICH-GRAPH-SKIP (master rulings 10:21Z option B and 10:54Z OPENAPI-VERSION)

Gate's live rail (two-writer cell `P6_eie_to_gate_to_ceg`, `TW_contract_live`)
went red on #455: the `enrich` action's graph leg is unlabelled
(`handlers._unlabelled_graph_fields`, L10-b / M-L10C-SCOPE), so a CEG two-writer
endpoint refuses it `line_provenance_absent` and the intent settles
`failed_terminal`. Production (Odoo) sends `converge` only.

- Rule: when the tenant's resolved contract declares `line_provenance`, the
  unlabelled leg (`_persist_and_sync`, `graph_fields` not supplied) records no
  intent and sends nothing; log `graph_write_requires_converge`, counter
  `eie_graph_write_skipped_total` {tenant, reason}. Persistence, event and score
  invalidation unchanged; the stored `EnrichResponse` is byte-identical.
- Visibility: no change to `EnrichResponse`, `openapi.yaml` or `VERSIONING.md`
  (master 10:54Z). Until 3.0.0 the skip is visible in logs and metrics only;
  the enrich response does not carry it. The Gate SDK takes a handler's return
  as the payload only (`runtime/execution.py` `_extract_payload`), so there is
  no envelope field to carry it.
- Unresolved contract (router raises or returns None) is Unknown: the leg runs
  as before; under a two-writer CEG that row is refused terminal and logged,
  never silently lost.
- `enrich-and-sync` calls `handle_enrich`, so it takes the same skip.
  `converge` (labelled, `graph_origin: "converge"`) is untouched.
- No migration: test stores may hold `failed_terminal` intents from this path;
  production holds none, because production never ran two-writer.
- Contract: `docs/contracts/data/graph_sync_intents.md` *Enrich graph leg on a
  two-writer endpoint*; tests `tests/unit/test_enrich_graph_skip.py`,
  `tests/contracts/tier2/test_enrich_graph_skip_contract.py`.

Found, not fixed:
- `enrich-and-sync` (`orchestration_layer.py` `_make_enrich_and_sync_handler`)
  calls `handle_enrich(tenant, payload)` without `packet`, so its operation id
  (`packet.header.packet_id`, D-7) is lost on that path.
- `enrich-and-sync` added `side_effects: "coordinated"` to the returned dict:
  a key outside `EnrichResponse`, which `openapi.yaml` declares
  `additionalProperties: false` (`:300`). Fixed: #493 (`ab1847d`) removed the
  key; the answer is exactly `EnrichResponse`.
