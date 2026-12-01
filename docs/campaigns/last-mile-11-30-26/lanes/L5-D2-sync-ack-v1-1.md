# Lane L5-D2 — `l9.ceg.sync-ack/v1.1` and unknown refusal reasons

- Implements: M-A2 ([`../DECISIONS.md`](../DECISIONS.md)); CEG addendum A2,
  `Quantum-L9/Cognitive.Engine.Graphs` PR #609,
  `docs/campaigns/last-mile-11-30-26/contracts/two-writer-contract-v1-A2.md`
- Status: merged `268c7e8` (#441)
- C-13: touches `app/engines/packet_router.py`; the PR names every other C-13
  file and states it needs no change
- Merge method: squash, off `main`, not stacked

## Objective

Lane L5-D (#435) treats any `rows[].reason` outside the v1 vocabulary as a
malformed block (retryable, never confirmed). A2 requires a v1 consumer to
treat an unknown reason as a refusal, and adds `ack_extensions` with a capture
report. EIE must classify both correctly.

## Scope

- A row listed with `outcome: "refused"` and any non-empty string `reason` is
  refused (fix and resend), whether or not EIE knows the reason; the reason is
  logged verbatim. Known v1 and A2 reasons (`extension_property_rejected`,
  `confidence_invalid`) are named constants.
- `outcome: "stale"` still requires `stale_sync_version`; any other outcome
  value still makes the block malformed (fail closed).
- Parse optional `ack_extensions: "l9.ceg.sync-ack/v1.1"` with
  `extensions: { captured: {<key>: <count>}, rejected_rows: <int> }`; a
  malformed extensions block does not change the v1 row classification but is
  logged; expose the captured key names to the caller (for L10-b's "CEG
  supports capture" signal) without acting on them in this lane.
- Without `ack_schema`, and with v1 only: unchanged.

## Exclusive write paths

- `app/engines/packet_router.py`
- `tests/unit/test_sync_ack_v1_1_classification.py`
- `tests/unit/test_sync_ack_v1_classification.py`, limited to turning the
  `unknown_reason` malformed case into an asserted refusal (M-D2-TEST)
- `docs/contracts/data/graph_sync_intents.md` (ack section)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Unknown refused reason → refused, reason logged; A2 reasons → refused.
- Unknown outcome → malformed (unchanged); stale rules unchanged.
- `ack_extensions` parsed; captured keys exposed; malformed extensions block
  leaves row classification intact.
- v1-only and no-`ack_schema` acks byte-identical to L5-D behaviour.
- `make check` green; CI green.

## Dependencies

None (L5-D merged).
