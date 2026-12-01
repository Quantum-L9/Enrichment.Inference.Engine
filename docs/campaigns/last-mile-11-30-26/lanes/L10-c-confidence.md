# Lane L10-c — per-field `X_confidence` on the wire

- Implements: M-L10-GO D10-2, M-A2 ([`../DECISIONS.md`](../DECISIONS.md));
  CEG addendum A2 (b)
- Status: merged `f661590` (#447, squash); converge v2 only, v1 is L10-c2; see [`../LANES.md`](../LANES.md)
- C-13: touches `app/engines/packet_router.py`; the PR names every other C-13
  file
- Merge method: squash, off `main`, not stacked

## Objective

Every enriched value EIE sends carries its confidence, so CEG stores it beside
the value.

## Scope

- For each `enriched` value X (declared or extension), add `X_confidence`: a
  finite float clamped to nothing, validated `0.0 <= v <= 1.0`; a value outside
  that range or non-finite is not sent (the companion is omitted and logged),
  so CEG never refuses the row with `confidence_invalid`.
- Source: the admitted field's evidence confidence; if none exists, no
  companion is sent (never fabricated).
- Never on an `observed` value.
- The row projection keeps `X_confidence` companions on enriched rows even when
  the domain spec does not declare them (A2 defines them for every enriched X).

## Exclusive write paths

- `app/engines/sync_field_set.py` (labelling)
- `app/engines/packet_router.py` (projection keeps companions)
- `tests/unit/test_enriched_confidence_companion.py`
- `app/engines/handlers.py`, limited to `converge_graph_fields` passing the
  admitted evidence confidences into `label` and the echo guard (M-L10C-SCOPE)
- `docs/contracts/data/graph_sync_intents.md`, one confidence-companion
  subsection, and one Tier 2 contract test under `tests/contracts/`
  (M-L10C-SCOPE)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Admitted value with confidence → `X_confidence` sent, in range.
- No confidence evidence → no companion.
- Out-of-range or non-finite → companion omitted and logged, row still sent.
- Observed values never carry a companion.
- `make check` green; CI green.

## Dependencies

L5-D2 merged. L10-b reuses the same projection rule for extension keys.
