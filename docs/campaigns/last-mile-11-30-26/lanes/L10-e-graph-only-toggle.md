# Lane L10-e — per-request graph-only toggle and cost attribution

- Implements: M-L10-GO requirement (2) ([`../DECISIONS.md`](../DECISIONS.md)),
  design [`../designs/l10-interop-defaults-and-toggle.md`](../designs/l10-interop-defaults-and-toggle.md)
- Status: dispatchable. Key `graph_only_targets: bool` (Q-L10-2, accepted);
  absent = OFF (Q-L10-3: build OFF; operator confirmation still owed)
- Merge method: squash, off `main`, not stacked

## Objective

The CRM user decides per request whether enrichment spends budget on
graph-only fields, and sees the cost difference per run.

## Scope

- Request key `graph_only_targets: bool` on converge v1 and v2, validated as
  boolean; absent = OFF, resolved in one place so L10-a reads the effective
  value.
- When OFF: the planner excludes targets whose declaration is `graphonly: true`
  (L10-d helper); when ON: included.
- Cost attribution: record the toggle and `tokens_crm_targets` /
  `tokens_graph_only_targets` (proportional rule, stated) on the run's durable
  result and in the response metadata.

## Exclusive write paths

- `app/models/schemas.py` (request field and response metadata)
- `app/engines/converge_request_v2.py`
- `app/engines/convergence_controller.py` (target selection and token split)
- `tests/unit/test_converge_graph_only_toggle.py`
- `docs/contracts/converge/` request and response contract docs for the key
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- OFF: no planned target is graph-only; no tokens attributed to graph-only.
- ON: graph-only targets planned; tokens split and recorded.
- Absent: behaves as OFF.
- Non-boolean value refused with a field error.
- CRM-mapped fields enriched and synced exactly as before in both modes.
- `make check` green; CI green.

## Dependencies

L10-d merged.
