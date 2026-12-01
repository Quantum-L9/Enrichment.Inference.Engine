# Lane L10-b — send admitted undeclared enriched fields as A2 extension keys

- Implements: M-L10-GO D10-1 (capture), M-A2 ([`../DECISIONS.md`](../DECISIONS.md));
  CEG addendum A2 (CEG PR #609, `contracts/two-writer-contract-v1-A2.md`)
- Status: dispatchable; L10-a (`c6156ac`), L10-c (`f661590`), L5-D2 and L10-e merged
- C-13: touches `app/engines/packet_router.py` and `app/engines/handlers.py`;
  the PR names every other C-13 file
- Merge method: squash, off `main`, not stacked

## Objective

Admitted discovered or inferred values whose field the domain does not declare
reach CEG as `enriched`, flat on the row (and on line items), where CEG
captures them as `xenr_<name>`.

## Scope

- Only when the run's effective graph-only toggle (L10-e) is ON, and only for
  admitted, non-null, scalar values (no fabrication; abstention preserved).
- The row projection keeps such keys instead of dropping them, only on an
  `enriched` row; never on a key that matches a declared property name.
- Pre-filter to A2's bounds so a bad key never refuses the whole row: at most
  32 extension keys per row, scalar values only, value ≤ 4 KiB, valid names;
  anything outside is not sent and is logged.
- CEG support signal: capture is on only when CEG reports `ack_extensions`
  (L5-D2). Until EIE has seen it for the tenant, admitted extension values stay
  pending in the durable graph-sync record and are sent by the next sync after
  support is seen (no loss; designs/l10-interop-defaults-and-toggle.md).
- Omission is safe: a run that sends no extension keys leaves CEG's captured
  values untouched (A2 "Omission").

## Exclusive write paths

- `app/engines/packet_router.py` (projection)
- `app/engines/handlers.py` (field-set input)
- `app/services/pg_store.py` (pending retention, if needed)
- `tests/unit/test_extension_capture_send.py`
- `docs/contracts/data/graph_sync_intents.md`, one *Extension keys* subsection,
  and one Tier 2 contract test under `tests/contracts/` (the Contract-Bound
  Change Gate requires a contract companion for `app/engines/` changes)
- one `CHANGELOG.md` entry

Shares `handlers.py` with L10-a2 (different functions: L10-b changes the
field-set input in `converge_graph_fields`, L10-a2 the capture in
`_run_canonical_converge`) and `packet_router.py` with nothing in flight.
Whichever of L10-b and L10-a2 merges second merges `main` in, never rebases
(M-SAME-FILE).

## Acceptance criteria and required tests

- Toggle ON + CEG support seen: admitted undeclared scalar values sent flat as
  `enriched`; declared names never duplicated.
- Toggle OFF: none sent.
- Bounds enforced before sending; a row with >32 candidates sends 32 and logs
  the rest; non-scalars never sent.
- Support not yet seen: values retained and sent later; nothing dropped.
- Observed rows never carry extension keys.
- `make check` green; CI green.

## Dependencies

L5-D2, L10-a, L10-e merged.

## As built (#454), recorded under M-L10B-SCOPE

#454 merges with three limits. Each fails closed, and lane
[`L10-b2-extension-completeness.md`](L10-b2-extension-completeness.md) removes
all three. L10 is not reported done until L10-b2 merges.

1. Extension keys are sent on rows only, never on line items.
2. Undeclared values that the request schema drops in `_run_canonical_converge`
   are not sent.
3. When the extension history (`_pending_graph_extensions`: pending values and
   keys CEG refused) cannot be read, no extension key is sent (the declared
   values still go), and that run's extension values are not kept for a later
   sync. This is separate from the echo guard's history
   (`_settled_graph_fields`): when that one cannot be read the guard
   suppresses nothing, so declared values CEG already holds are sent again.
   That rule ("no history means resend, never drop") predates L10-b, and the
   resend is safe.

EIE sender-side rules, stricter than A2 and not changes to it:

- names are lower snake case of at most 64 characters;
- `X_confidence` companions count toward the 32-key limit.
