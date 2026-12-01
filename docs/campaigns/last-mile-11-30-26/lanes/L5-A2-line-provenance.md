# Lane L5-A2 — row `line_provenance` from the spec declaration

- Implements: Q-L5-2, M-FROZEN-V1, M-APPROVE ([`../DECISIONS.md`](../DECISIONS.md))
- PR: #434 (contains #433's commits)
- Merge method: squash; the master closes #433 as superseded (M-NOSTACK)

## Objective

Under the FROZEN two-writer contract v1, every facility sync row must carry the
row property `line_provenance`, and every line item's `provenance` must equal
it. EIE always sends `enriched`.

## Scope

- Constant `LINE_PROVENANCE = "line_provenance"`. When the row schema declares
  it, it is row metadata, never a value field: `select()` never selects it.
- `label()` stamps `line_provenance: "enriched"` on every non-empty row whose
  schema declares it; an empty row stays empty.
- When the row schema declares `line_provenance`, every item-provenance
  (`map` / `list<map>`) full-mode field is sent only as `enriched` (observed
  fallback disabled), so items always match the row.
- Echo guard: never drops the stamp while the row carries a value; empties a
  row only after it actually suppressed a field.
- Undeclared: byte-identical to before.
- Cutover order documented in `docs/contracts/data/graph_sync_intents.md`.

Declined alternatives (CTO answers, 2026-12-01): a one-line `handlers.py`
change to close a residual (undeclared schema plus a legacy field literally
named `line_provenance`), because `handlers.py` is C-13 and no shipped spec
reaches the case (pinned by a test instead); stamping in `packet_router.py`,
because the approved design stamps in `label()`.

## Exclusive write paths

- `app/engines/sync_field_set.py`
- `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`
- `docs/contracts/data/graph_sync_intents.md`
- `tests/unit/test_sync_field_set_line_provenance.py`
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Declared: every non-empty row carries `line_provenance: "enriched"`,
  including rows with no list field and after the echo guard.
- Item provenance is always `enriched` when declared; no observed item.
- `line_provenance` is never selected as a value field.
- Undeclared: unchanged.
- Echo-guard regressions: an item field named `line`; an unsuppressed row
  returned unchanged; the pinned residual case.
- `make check` green; CI green; review threads resolved.

## Dependencies

L5-A (contained in the same PR).
