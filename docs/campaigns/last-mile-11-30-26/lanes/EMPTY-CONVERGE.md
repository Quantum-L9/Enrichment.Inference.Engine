# Lane EMPTY-CONVERGE — an empty converge writes nothing to the graph

- Decision: EMPTY-CONVERGE (master ruling 2026-12-02 14:06Z; "the
  X-CEG-ROWREFUSE row again, by another door")
- Flow: AUDIT-FLOW. Code to this spec, then publish. The auditor then adds
  failing tests to the same PR; the code is fixed and those tests are never
  edited.
- Merge method: squash, off `main`, not stacked
- C-13: `app/engines/handlers.py` and `app/engines/packet_router.py` are in the
  transport bundle. Lockstep: contract subsection *Empty field set* in
  `docs/contracts/data/graph_sync_intents.md`, tier-2 test
  `tests/contracts/tier2/test_empty_converge_contract.py`, and a CHANGELOG
  *Fixed* entry.

## Defect

A converge whose final field set carries no value still sent an identity-only
row `{facility_id}`. The usual case is the echo guard suppressing every value.

- On an unproven tenant it sent the probe, then `{facility_id}`. L5-GUARD-2
  did not stop it, because the row withheld no shared field.
- On Neo4j Enterprise, for a facility CEG has not seen, the row fails the
  required `name` constraint and retries until `failed_terminal`.
- On Community it creates a stub `:Facility`.

The path existed on `main` whenever the echo guard suppressed everything.
#491 made it reachable for an all-echo converge. The auditor found it at
#491's head.

## No legitimate identity-only row

Checked before part 2 was built:

- Every entity row is built by `project_graph_sync_row` (the single wire-row
  choke point). Its non-wire caller, `_pending_graph_extensions`, reads only
  the extension names.
- The probe is a different packet: `probe_graph_sync_contract` sends
  `[{}]`.
- Relationship rows are built separately (`_relationship_sync_row`).
- A line-only or delete-only row carries its line field, an empty list
  included, so it is not identity-only.
- The contract already states that the identity-only row "is never a probe:
  on a flags-off CEG it creates a stub node" (*Two-writer guard*).

## Fix

1. `handlers._run_canonical_converge` records no intent when the graph leg's
   final field set carries no value (`_no_fields_to_write`). It logs
   `converge_graph_write_skipped` with reason `no_fields_to_write` and counts
   `eie_graph_write_skipped_total` {`tenant`, `reason`}, the
   ENRICH-GRAPH-SKIP counter. Persistence and the answer are unchanged.
2. `packet_router.project_graph_sync_row` refuses a row that would carry
   nothing but the identity (`identity_only`, defect reason
   `identity_only_row`). `notify_graph_sync` settles that refusal as
   `refused` / `identity_only_row`, logs
   `graph_sync_refused_identity_only_row`, and sends no probe and no row.

Both parts use one value definition,
`packet_router.carries_row_values(fields, contract)`. The id property,
`line_provenance`, `sync_version`, a declared `X_provenance`, an
`X_confidence` companion and EIE's `eie:*` marks are not values. A declared
field (a `None` clear included), a line list (an empty one included) and an
A2 extension key are values.

The go-live checklist in
[`G6-ORDER-A-RUNBOOK.md`](G6-ORDER-A-RUNBOOK.md) gains item 4.

## Existing tests that encode identity-only rows (open: CTO-QUESTION EMPTY-CONVERGE-TESTS)

With part 2 inside `project_graph_sync_row`, 22 existing tests fail. None is a
production row. Each asserts an identity-only projection, or uses one as a
transport fixture:

| File | Count | Note |
| --- | --- | --- |
| `tests/contracts/test_eie_native_l2_validated_row_contract.py` | 9 | |
| `tests/contracts/tier2/test_l5_guard_contract.py::test_an_unproven_plasticos_row_is_its_identity_only` | 3 | L5-GUARD contract test |
| `tests/test_pr21_packet_router.py` | 3 | sends `fields={}` |
| `tests/unit/test_eie_native_e5_generic_projection.py` | 3 | |
| `tests/unit/test_enriched_confidence_companion.py` | 2 | |
| `tests/unit/test_eie_native_e4_typed_evidence.py` | 1 | |
| `tests/unit/test_extension_completeness.py::test_audit_489_an_unsendable_item_key_never_defeats_the_echo_guard` | 1 | Its harness requires the all-echo converge to sync (part 1) |

With the same guard in the send path instead (the projection flags the row
and `notify_graph_sync` refuses it before the probe), 4 fail: the three
`pr21` transport tests and `audit_489`. These are outside this lane's paths.
The choice is the CTO's.

## Proof

- `tests/contracts/tier2/test_empty_converge_contract.py`: 12 passed.
- `ruff check`, `ruff format --check` and `mypy` are clean on the touched
  modules.
- The baseline on `main` of the affected test files has one error, the
  pre-existing collection error of `tests/e2e/gate_loop/probes/eie_projection_probe.py`.

## Exclusive paths

- `app/engines/handlers.py`
- `app/engines/packet_router.py`
- `docs/contracts/data/graph_sync_intents.md` (new subsection)
- `tests/contracts/tier2/test_empty_converge_contract.py`
- `CHANGELOG.md` (one *Fixed* entry)
- `docs/campaigns/last-mile-11-30-26/lanes/G6-ORDER-A-RUNBOOK.md` (checklist item 4)
- this file
