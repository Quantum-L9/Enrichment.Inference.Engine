# LAST-MILE-MATCHING-2026-11-30 — EIE lane record

Repository: `Quantum-L9/Enrichment.Inference.Engine`. Kept by the EIE CTO
(session `session_017xwbxxkx1LzX997zwHp12i`), appended as lanes change.

Cross-repository contracts and operator decisions (D1, the FROZEN two-writer
contract v1 with addenda A1 and A1.1, the L5 design approval, the F11 reversal
for PlasticOS, L10) are recorded by the master CTO in Cursor-Governance
[`docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md).
This file does not restate them; it cites them by id.

Baseline: EIE `main` `0220872` (2026-11-30), CEG `main` `d10d88b` at
assignment.

Proof convention: "combined" means `make check` plus `pytest tests/unit
tests/contracts` and the two cross-engine integration files on `main` plus the
listed heads, with `CEG_REPO` and `CEG_PYTHON` set to a CEG `main` checkout.
The full local `make test` is NOT_RUN (governance gate; accepted by the master
with each PR's CI as proof).

## Lanes

| Lane | Objective | Implements | Exclusive write paths | PR | Head (full) | Proof | Auditor | Status | Open questions |
|---|---|---|---|---|---|---|---|---|---|
| F17 | WaterfallEngine caller census (read-only) | master Q2 | none | none | n/a | census verified by CTO (13 test constructions, 0 live callers) | none yet | done | ARCH-004 cleanup lane: approved after L5, design pending |
| L5-A | `syncobserved: false` opt-out of the observed fallback | L5 design, D1 | `app/engines/sync_field_set.py`, `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`, `docs/contracts/data/graph_sync_intents.md`, `tests/unit/test_sync_field_set_syncobserved.py` | #433 | `8815951ccb23410a9589a9542dc0a66112e2b70b` | combined (main `0220872` + #432 + #433): check pass, 3424 passed, 1 known failure (finding N-1) | none yet | superseded by #434 (squash contains it) | none |
| L5-B | PROCESSES `line_id` = Odoo material profile id; omit field when every profile is skipped | L5 design, Q1=(c), Q-L5-1 | `app/engines/polymer_capability.py`, `tests/unit/test_polymer_capability_producer.py`, `tests/unit/test_eie_native_e5_shape_characterization.py`, `docs/contracts/data/graph-schema.yaml`, `tests/contracts/test_processes_line_identity_contract.py` | #432 | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | combined (all L5 heads): check pass, 3546 passed, 5 known failures (N-1) | none yet | merged `040dcee` | legacy `capability_id` line cleanup: rollout prerequisite, tracked by master |
| L5-A2 | Row `line_provenance: enriched` from the spec declaration; item provenance forced enriched | L5 design, Q-L5-2, FROZEN v1 | `app/engines/sync_field_set.py`, the two contract docs above, `tests/unit/test_sync_field_set_line_provenance.py` | #434 | `52ffbf0a9fe4e5d026fd8704ad486a9c37703049` (moving) | pending re-proof on the new head | none yet | in review; squash-merge route (contains #433) | none open (handlers.py and packet_router alternatives declined; cutover order documented) |
| L5-A3 | Reject a non-boolean `syncobserved` at spec publication | follow-up of L5-A | `app/engines/domain_spec_schema.py`, `tests/contracts/test_domain_spec_syncobserved_contract.py` | #436 | `9797da85f20f5936f871c562e1b8496083598f38` | combined (all L5 heads), see L5-B | none yet | merged `2be0d2c` | none |
| L5-D | Classify `l9.ceg.sync-ack/v1`; keep refused/stale rows out of settled history; drop items lacking the declared `edgeidentity` | L5 design, FROZEN v1 | `app/engines/packet_router.py` (C-13), `app/services/pg_store.py`, `tests/unit/test_sync_ack_v1_classification.py`, `tests/unit/test_graph_sync_settled_ack_v1.py` | #435 | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | combined (all L5 heads), see L5-B | none yet | merged `83f5dc3` | none |
| L5-C | PlasticOS 0.6.3 full mode via the reviewed-revision workflow; snapshot refresh; new pair record; `syncobserved: false` on every governed Facility property | L5 design, F11 reversal for PlasticOS, A1.1 | `domains/plasticos/**` (new revision, `current.json`, `spec.yaml`), `tests/fixtures/ceg/**`, `tests/contracts/ceg_revision.py`, the pair record, PlasticOS-bound F11 pinning tests | not published | local `020216d` | prepared against CEG branch `lane/l-l5-two-writer-lines`; must make N-1 pass against the gated CEG `main` | none yet | waiting for `GATE eie-l5-C <ceg main sha>` (CEG #604) | none |

## Design notes

### 2026-11-30 — N-1: five cross-engine tests fail on unmodified `main`

With `CEG_REPO` and `CEG_PYTHON` set to CEG `main` `baf2859`, five tests fail
on EIE `main` `0220872` and identically on every combined L5 revision:
`tests/integration/test_live_ceg_typed_row_contract.py::test_eie_row_contract_matches_the_live_ceg_spec`
(`Facility.processed_polymers[].provenance: declared by CEG, not by EIE`) and
four in `tests/integration/test_cross_engine_native_release.py`
(`test_native_fixtures_pass_with_two_distinct_hashes_but_approvals_unknown`,
`test_isolated_receipts_enable_exact_pair_record_not_identical_yaml` with
`KeyError: 'approvals'`, `test_post_review_tamper_refuses_release_even_if_native_spec_still_valid`,
`test_independent_readonly_roots_refuse_partial_pair_and_restore_prior_pair`).
Without `CEG_PYTHON` the native-release tests skip, which is why CI does not
show them. Owner: L5-C, which must make all five pass against the gated CEG
`main`; the `KeyError` may be a CEG release-tool output change and is
diagnosed first.

### 2026-11-30 — L10 (`beyond-crm-fields-01`) EIE side, design only (held)

Today discovered or inferred fields are lost at three gates: the request-schema
cut (`app/engines/converge_contract.py:33-47`, called from
`app/engines/handlers.py`), the row projection
(`app/engines/packet_router.py`, undeclared fields dropped), and CEG's
declared projection. Smallest change: L10-a splits the graph leg's field set
from the response's (admitted, non-null values of fields the cartridge row
schema declares and marks graph-writable but the request schema does not name;
same facility row, labelled `enriched`; response to Odoo unchanged; C-13
applies). L10-b declares those properties in the cartridge and the CEG pack.
Decisions with the operator: D10-1 declared-only (recommended) versus an open
extension-properties addendum; D10-2 per-field confidence on the wire
(addendum); D10-3 a `graphonly: true` marker (recommended); D10-4 recording
undeclared inferences as `schema_proposals` evidence.

### 2026-11-30 — Infra and signing lane proposal (held for operator approval)

`GATE_REGISTRATION_ENABLED` defaults to `True` (`app/core/config.py:84-92`)
and every deployment file sets it true; Gate asks for `false` in staging and
prod. EIE signs with `hmac-sha256` under its own key ids in every environment
(`infra/k8s/helm/enrichment-api/values*.yaml`, kustomize base,
`.env.example`); Gate asks for ed25519 under EIE's caller-policy key id.
Meeting both changes protected `infra/k8s/**` files and needs ed25519 key
material provisioned by ops, never committed.

### 2026-11-30 — Rollout prerequisites recorded for the master

Legacy PROCESSES lines keyed by `capability_id` are removed by Odoo's first
`observed` sync per facility under the FROZEN v1 list semantics. Cutover
order: CEG pack declaring `line_provenance` live before any EIE revision that
declares it; `sync_writer_scoped_line_delete_enabled` on only after both
writers send `line_provenance`.
