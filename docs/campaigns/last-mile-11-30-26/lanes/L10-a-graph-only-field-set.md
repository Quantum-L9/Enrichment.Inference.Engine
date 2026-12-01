# Lane L10-a — send admitted graph-only fields to CEG

- Implements: M-L10-GO D10-1 (declared part), D10-3 ([`../DECISIONS.md`](../DECISIONS.md))
- Status: in review as #448; scope answers M-L10A-SCOPE; see [`../LANES.md`](../LANES.md)
- C-13: touches `app/engines/handlers.py`; the PR names every other C-13 file
  and states it needs no change
- Merge method: squash, off `main`, not stacked

## Objective

On a completed converge, admitted values of declared graph-only fields (not in
the request schema) reach CEG on the same row as `enriched`, while the response
to the CRM stays exactly as today.

## Scope

- Before the request-schema cut (`app/engines/converge_contract.py`), capture
  the admitted, non-null values of fields the domain row schema marks
  `graphonly: true` (L10-d helper) and the request schema does not name.
- Pass them to `converge_graph_fields` as additional admitted input only when
  the run's graph-only toggle (L10-e) is ON.
- Labelled `enriched` through the existing full-mode path; `line_provenance`
  stamping applies.
- No fabricated value: abstentions and unadmitted evidence never pass.

## Exclusive write paths

- `app/engines/converge_contract.py`
- `app/engines/handlers.py`
- `tests/unit/test_converge_graph_only_field_set.py`
- `docs/contracts/data/graph_sync_intents.md`, one paragraph in *Field set
  and provenance*, and one Tier 2 contract test under `tests/contracts/`
  (M-L10A-SCOPE)
- one `CHANGELOG.md` entry

Capture is v1 only (M-L10A-SCOPE); v2 is lane
[L10-a2](L10-a2-graph-only-v2.md).

## Acceptance criteria and required tests

- Effective toggle ON (the request value, or L10-e's confirmed default when
  absent): an admitted graph-only value reaches the graph field set as
  `enriched`; the response `fields` are unchanged (⊆ request schema).
- Effective toggle OFF (the request value, or L10-e's confirmed default when
  absent): no graph-only value reaches the field set. L10-a reads the
  effective value L10-e resolves; it never applies its own default.
- Unadmitted, null or abstained graph-only values never sent.
- Non-graph-only fields unchanged; a domain without `graphonly` unchanged.
- `make check` green; CI green.

## Dependencies

L10-d merged; L10-e (toggle) merged or its key name frozen.
