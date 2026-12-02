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
2. Decision EMPTY-CONVERGE-TESTS (b) (master, 14:17Z):
   `packet_router.project_graph_sync_row` marks a row that carries nothing but
   the identity as `identity_only`. It still returns the row, so L5-GUARD's
   tier-2 projection contract is unchanged. `PacketRouter.notify_graph_sync`,
   the one send of an entity row, refuses it before any probe or send, on the
   first projection and again on the row it would send. The outcome is
   `refused` / `identity_only_row`, logged as
   `graph_sync_refused_identity_only_row`.

Both parts use one value definition,
`packet_router.carries_row_values(fields, contract)`. The id property,
`line_provenance`, `sync_version`, a declared `X_provenance`, an
`X_confidence` companion and EIE's `eie:*` marks are not values. A declared
field (a `None` clear included), a line list (an empty one included) and an
A2 extension key are values.

The go-live checklist in
[`G6-ORDER-A-RUNBOOK.md`](G6-ORDER-A-RUNBOOK.md) gains item 4.

## Single choke point

`tests/contracts/tier2/test_empty_converge_contract.py` proves it from `app/`.

- Every `route`/`route_fire_and_forget` call whose action is `"sync"` is one
  of three. The action is a literal, or a module constant resolved by import.
  - `probe_graph_sync_contract` sends the probe, `[{}]`.
  - `notify_graph_sync` sends every entity row, and is guarded.
  - `_send_relationship` sends one relationship row.
- Only the fire-and-forget wrapper forwards an unresolved action, and no
  caller passes it `"sync"`.
- `build_graph_sync_packet` has no caller.
- The one keyword `action="sync"` is in `app.engines.graph_sync_client`. It is
  staged and unreachable (`STAGED_ARTIFACTS`, EIE-006).
- Inside `notify_graph_sync`, the two `identity_only` checks precede the probe
  and the send.

With the first check removed, the behaviour test and the ordering test fail
(checked locally).

## Changed tests (7)

No assertion is removed or relaxed. Each test used an identity-only row as a
fixture, or asserted the defect.

| Test | Change | Reason |
| --- | --- | --- |
| `tests/test_pr21_packet_router.py::test_notify_graph_sync_returns_the_confirmed_acknowledgment` | `fields={}` → `{"material_type": "HDPE"}` (declared) | `fields={}` was an identity-only transport fixture |
| `tests/test_pr21_packet_router.py::test_notify_graph_sync_returns_none_on_worker_failure_packet` | `fields={"x": 1}` (undeclared, dropped) → `{"material_type": "HDPE"}` | same |
| `tests/test_pr21_packet_router.py::test_acknowledgment_is_checked_against_the_domains_own_endpoint` | in-test copy of the spec whose PolymerFamily declares `name`; `fields={"name": …}`; tenant made live | that endpoint declared only its id, so every row was identity-only; live so the value is not withheld (L5-GUARD) |
| `tests/contracts/test_graph_sync_contract.py::test_ack_is_checked_against_the_domains_resolved_endpoint` | in-test spec with Facility `name`; `fields={"name": …}`; live, re-made live before the second call | id-only endpoint; a plain OK demotes liveness (L5-GUARD), as `test_graph_sync_outcome.py` already does |
| `tests/contracts/test_graph_sync_contract.py::test_sync_contract_is_the_tenants_not_the_payload_domains` | in-test BETA spec with Facility `name`; `fields={"name": …}`; live | id-only endpoint |
| `tests/unit/test_graph_sync_outcome.py::test_without_on_outcome_the_answer_is_unchanged` | `fields={}` → `{"capacity": 2.5}` (declared; router already live) | identity-only fixture |
| `tests/unit/test_extension_completeness.py::test_audit_489_an_unsendable_item_key_never_defeats_the_echo_guard` | the all-echo second converge now asserts no sync at all (`await_count == 0`) instead of "`handled_items` not in the sent fields" | part 1: an all-echo converge records no intent; nothing sent implies `handled_items` not sent (stronger) |

The 4 I first measured missed the 3 `notify_graph_sync` tests outside the
grep (`test_graph_sync_contract.py` ×2, `test_graph_sync_outcome.py` ×1). The
PR-fast scope found them.

## Proof

- `tests/contracts/tier2/test_empty_converge_contract.py`: 15 passed.
- PR-fast scope (`Repo.mk` `test-fast` paths, run with xdist): 4695 passed,
  3 skipped, 0 failed.
- `ruff check`, `ruff format --check` and `mypy` are clean on the touched
  modules.
- The baseline on `main` of the affected test files has one error, the
  pre-existing collection error of `tests/e2e/gate_loop/probes/eie_projection_probe.py`.

## Exclusive paths

- `app/engines/handlers.py`
- `app/engines/packet_router.py`
- `docs/contracts/data/graph_sync_intents.md` (new subsection)
- `tests/contracts/tier2/test_empty_converge_contract.py`
- the 7 changed tests above (decision EMPTY-CONVERGE-TESTS (b))
- `CHANGELOG.md` (one *Fixed* entry)
- `docs/campaigns/last-mile-11-30-26/lanes/G6-ORDER-A-RUNBOOK.md` (checklist item 4)
- this file
