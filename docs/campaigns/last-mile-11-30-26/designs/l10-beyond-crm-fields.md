# L10 `beyond-crm-fields-01` — EIE side (design only, held)

Status: design delivered to the master 2026-11-30; D10-1..4 with the operator
(M-L10). No lane is dispatched until GO.

## Facts on `main` (2026-11-30)

1. The converge graph leg sends only domain-declared fields. Three gates
   drop anything else:
   - the request-schema cut, `app/engines/converge_contract.py:33-47`, called
     from `app/engines/handlers.py` before persistence and the graph leg
     (the loop does produce such fields:
     `handlers.converge_fields_outside_schema_dropped` logs them);
   - the row projection, `app/engines/packet_router.py`
     (`project_graph_sync_row`): undeclared fields and `evidenceonly`
     properties are dropped;
   - CEG's declared projection (`sync_declared_projection_enabled`, required
     true under FROZEN v1).
2. `schema_proposer` / `handle_discover` output never reaches the live converge
   sync path. The SDK `discover` action (`app/engines/handlers.py` ~827-860)
   returns a `schema_proposal` in its response only. The HTTP converge router
   (`app/api/v1/converge.py`, mounted at `app/main.py:44,509`) proposes
   (~926) and applies on human approval (`POST /converge/{run_id}/approve`,
   ~974-1005), persisting to `schema_proposals`; approved proposals become
   spec revisions via `app/services/domain_spec_workflow.py`. Production
   reachability of those routes behind Gate: UNKNOWN.
3. PlasticOS-specific code on that path: `app/engines/handlers.py` ~625
   imports `shape_graph_fields` from `app/engines/polymer_capability.py`
   (acts only for domain `plasticos`). Everything else is domain data under
   `domains/plasticos/`.

## Smallest change

- **L10-a** (`app/engines/converge_contract.py`, `app/engines/handlers.py`,
  input to `sync_field_set.select`): before the request-schema cut, capture the
  admitted, non-null values (no fabrication; abstention preserved) of fields
  the domain row schema declares and marks graph-writable but the request
  schema does not name; pass them to `converge_graph_fields`. Same facility
  row, labelled `enriched`. Response to Odoo unchanged (no CRM writeback
  change). C-13 applies: name every lockstep file.
- **L10-b** (PlasticOS revision plus the CEG pack, mirrored by CEG): declare the
  beyond-CRM Facility properties with `X_provenance` and `syncobserved: false`.

## Decisions needed

- D10-1: declared fields only (recommended; novel fields go through
  `schema_proposer` → approval → revision → CEG mirror) versus an open
  extension-properties addendum.
- D10-2: per-field confidence on the wire (an `X_confidence: float` companion
  addendum, shape frozen by CEG) or not.
- D10-3: the graph-writable marker: an explicit `graphonly: true` key
  (recommended) versus reusing subject-type `fields` lists.
- D10-4: record undeclared inference outputs as `schema_proposals` evidence.

Constraints: FROZEN v1 + A1 unchanged unless an addendum is frozen; EIE never
sends `observed` for PlasticOS (M-F11; the generic engine keeps F11 for domains
that do not opt out, and graph-only and extension values are always
`enriched`); EIE core generic.

## Operator decisions (2026-12-01, decision M-L10-GO)

- D10-1 = CAPTURE: admitted discovered or inferred fields beyond the
  CRM-mapped set are sent as `enriched`; declared ones on the row as today,
  undeclared ones as extension keys CEG captures (shape frozen by CEG).
- D10-2 = YES: per-field confidence on the wire (`X_confidence` or CEG's
  frozen equivalent; addendum A2, frozen by CEG).
- D10-3 = an explicit `graphonly: true` marker in the domain declaration.
- D10-4 = YES: undeclared inference outputs are recorded as schema proposals.
- Interoperability on by default; a per-request user toggle for graph-only
  enrichment. Design: [`l10-interop-defaults-and-toggle.md`](l10-interop-defaults-and-toggle.md).
- Lane specs: `lanes/L10-*.md`.
