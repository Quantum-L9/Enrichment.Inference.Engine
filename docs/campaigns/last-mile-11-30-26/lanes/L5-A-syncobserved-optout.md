# Lane L5-A — per-field `syncobserved: false` opt-out

- Implements: D1, M-APPROVE ([`../DECISIONS.md`](../DECISIONS.md))
- PR: #433 (superseded: squash-merged inside #434, decision M-NOSTACK)
- Merge method: squash, via #434

## Objective

In full mode, `app/engines/sync_field_set._choose` sends an admitted value as
`enriched`, else falls back to the consumer's observed value as `observed`
(F11, 2026-11-24 ruling). Under D1 the consumer writes some fields itself, so
EIE must never re-emit the consumer's observation for those fields.

## Scope

A generic declaration key `syncobserved: false` (default true when absent). A
full-mode field carrying it is sent only when admitted and not graph-origin, as
`enriched`; otherwise it is not sent. Conflict and graph-origin exclusion are
unchanged. The key is EIE-only and is not part of the typed shape compared by
`app/engines/domain_spec_compatibility._shape_defects`. Any value other than
literal `true` disables the fallback (fail closed).

Non-goals: no field, node or cartridge name in core (G6); no change to
`handlers.py`, `packet_router.py`, `polymer_capability.py`, `domains/`.

## Exclusive write paths

- `app/engines/sync_field_set.py`
- `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`
- `docs/contracts/data/graph_sync_intents.md`
- `tests/unit/test_sync_field_set_syncobserved.py`
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Opted-out field with only an observed value: not sent, no provenance.
- Opted-out field admitted: sent as `enriched`.
- Opted-out field graph-origin: not sent.
- Non-opted full-mode field: observed fallback unchanged (F11).
- Legacy fields byte-identical; no row schema: selection equals admitted.
- `make check` green; CI green.

## Dependencies

None. L5-A2 builds on it (same file).
