# Lane SYNC-ACK-A3 — the exact top-level member set of a two-writer ack

- Implements: M-A3 ([`../DECISIONS.md`](../DECISIONS.md)), contract addendum A3
- Status: merged `5fe35b9` (#449, squash); see [`../LANES.md`](../LANES.md)
- C-13: touches `app/engines/packet_router.py`; the PR names every other C-13
  file and states it needs no change
- Merge method: squash, off `main`, not stacked
- Shares `packet_router.py` with L10-c (projection). The two change disjoint
  functions; whichever merges second merges `main` in, never rebases.

## Defect

`parse_sync_ack_v1` (`app/engines/packet_router.py`, on `main` `fb828b3`) reads
only `ack_schema`, `rows`, `rows_truncated` and `lines` from the top level of an
ack and ignores every other member. A3 says an ack may carry a fixed set of
other members and that any other unknown member is refused. Today EIE accepts
an ack carrying an unknown member as a valid confirmation.

## Scope

1. A v1 or v1.1 ack (`ack_schema` present) may carry, besides `ack_schema`,
   `rows`, `rows_truncated` and `lines`:
   - the legacy summary members `status`, `entity_type`, `synced_count`,
     `stale_count`, `undeclared_properties`, `unmatched_count`,
     `rejected_count`;
   - `ack_extensions` and `extensions` (A2). These are permitted member names
     whatever their values; their values keep L5-D2's handling unchanged (an
     unknown `ack_extensions` version or a malformed `extensions` block is
     logged and ignored and never changes how a row is classified, as
     `test_sync_ack_v1_1_classification.py` `unknown_version` pins).
   This lane changes which members are permitted, nothing else. Row
   classification is unchanged: `sync_ack_row_outcome` keeps checking
   `entity_type` against the sent endpoint (endpoint safety) and keeps requiring
   `status`/`synced_count` evidence before it confirms an unlisted row. The
   master answered A3-CLASSIFY with (a) (M-A3-CLASSIFY): A3 forbids refusing an
   ack for carrying these members; it does not remove the endpoint check, so no
   classification change is made.
2. Any other top-level member makes the versioned block malformed: it never
   confirms a row, and the row stays retryable with reason `ack_malformed`,
   exactly as a malformed block is treated today.
3. A result without `ack_schema` is not a two-writer ack and is classified by
   `status`, as today. In particular the all-rejected shape
   `{status: "all_rejected", entity_type, synced_count: 0, rejected_count}`
   remains a refused batch (`all_rejected`, `_rejected_in_full`); this lane adds
   the test that pins it, and changes nothing there unless the test shows a
   gap.
4. The member sets are named constants, one place, so a later addendum edits
   one line.

## Exclusive write paths

- `app/engines/packet_router.py` (`parse_sync_ack_v1` and its member constants)
- `tests/unit/test_sync_ack_a3_member_set.py`
- `docs/contracts/data/graph_sync_intents.md` (ack section)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing test first: an ack whose top level carries an unknown member (for
  example `surprise: 1`) confirms a row on `main` and is malformed on the
  branch.
- Each of the seven legacy summary members, alone and together, is ignored: the
  block still parses and classifies rows as before.
- `ack_extensions` and `extensions` are permitted member names with any
  value; an unknown `ack_extensions` version still leaves the row classified as
  before (the existing `unknown_version` case passes unchanged).
- No row outcome changes for any ack that carries only permitted members.
- The all-rejected shape without `ack_schema` is a refused batch.
- A result without `ack_schema` and `status: success` is classified as today.
- Existing sync-ack tests (`test_sync_ack_v1_classification.py`,
  `test_sync_ack_v1_1_classification.py`) pass unchanged.
- `make check` green; scoped pytest green apart from the known N-1 set; CI green.

## Dependencies

None (L5-D2 merged). Coordinate with L10-c only through `main`, as above.
