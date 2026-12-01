# Lane L5-D — `l9.ceg.sync-ack/v1` classification and settled history

- Implements: M-FROZEN-V1, M-APPROVE ([`../DECISIONS.md`](../DECISIONS.md))
- PR: #435, merged (`83f5dc3`)
- Merge method: squash
- C-13: touches `app/engines/packet_router.py`. The PR states that
  `app/main.py`, `app/api/v1/chassis_endpoint.py`,
  `app/services/chassis_handlers.py`, `app/engines/orchestration_layer.py`,
  `app/engines/handlers.py`, `app/engines/graph_sync_client.py`,
  `app/services/gate_client.py` and `app/middleware/gate_ingress.py` need no
  change.

## Objective

Classify CEG's versioned sync result so refused and stale rows are never
treated as confirmed, and keep them out of the echo guard's settled history.

## Scope

- With `ack_schema: "l9.ceg.sync-ack/v1"`: a listed `refused` row is refused
  (fix and resend, never a blind retry); a listed `stale` row is terminal and
  never confirmation; any `writer_node_unmapped` refuses every row; an
  unlisted row is confirmed only when the list is complete; with
  `rows_truncated` an unlisted row is retryable. A malformed block never
  confirms.
- Without `ack_schema`: classification exactly as before.
- `pg_store.graph_sync_settled_fields` excludes refused and stale rows.
- When the endpoint's childsync declares `edgeidentity`, items lacking it are
  dropped at projection; if none remain the field is omitted (never `[]`).
  Without the declaration: unchanged.
- `sync_version` property name unchanged (FROZEN v1).

## Exclusive write paths

- `app/engines/packet_router.py`
- `app/services/pg_store.py`
- `tests/unit/test_sync_ack_v1_classification.py`
- `tests/unit/test_graph_sync_settled_ack_v1.py`
- `docs/contracts/data/graph_sync_intents.md` (ack section)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Each refusal reason → refused; stale → not retried, not confirmation;
  truncated plus unlisted → retryable; complete plus unlisted → acknowledged;
  `writer_node_unmapped` → all rows refused with the fix logged.
- No `ack_schema` → byte-identical classification.
- Settled history excludes refused/stale rows.
- `edgeidentity` drop/omit with and without declaration.
- `make check` green; CI green.

## Dependencies

None.
