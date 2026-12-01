# Lane OPENAPI-EXTRA — make the `EnrichRequest` document match the runtime

- Implements: M-OPENAPI-EXTRA ([`../DECISIONS.md`](../DECISIONS.md))
- Status: merged `613104a` (#450, squash)
- Merge method: squash, off `main`, not stacked

## Defect

`docs/contracts/api/openapi.yaml` declares `EnrichRequest` with
`additionalProperties: false`. The model it documents, `EnrichRequest` in
`app/models/schemas.py`, sets no `extra` policy, so Pydantic's default applies:
unknown members are accepted and silently dropped (verified on `main`
`a8a35c3`). The published contract and the runtime disagree.

## Direction, and why

The document changes to match the runtime. Unknown members on converge v1 stay
accepted and ignored.

Making the runtime strict instead (`extra="forbid"`) would refuse requests that
every CRM caller (Odoo, Salesforce) can send today, and it would break the
rollout rule just given to Odoo (an older EIE silently ignores
`graph_only_targets`). That changes the public contract, so it is an Ask-First
decision for the operator and is not taken in this lane. Converge v2 is
unaffected: its request already refuses unknown members by design
(`converge_request_v2.py`).

## Scope

1. `EnrichRequest` in `openapi.yaml`: replace `additionalProperties: false`
   with the accepted-and-ignored rule, stated in the schema description, and
   correct the stale `x-source-file` line reference.
2. A contract test that pins the agreement in both directions: the model's
   `extra` policy and the document's `additionalProperties` for `EnrichRequest`
   must agree, so either side changing alone fails.
3. Any existing contract test that asserts `additionalProperties: false` for
   `EnrichRequest` is corrected to the new rule (a test defect: it encoded a
   contract the runtime never had); other schemas are untouched.

## Exclusive write paths

- `docs/contracts/api/openapi.yaml` (the `EnrichRequest` schema only)
- `tests/contracts/test_enrich_request_extra_policy.py`
- `tests/contracts/test_enrich_request_identity.py`, limited to the assertion
  `documented.get("additionalProperties") is False` (line 409 on `main`) and its
  docstring; the lockstep intent (every model field is documented) stays
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- The new agreement test fails on `main` and passes on the branch.
- No runtime change: `app/models/schemas.py` is not touched.
- `make check` green; scoped pytest green apart from the known N-1 set; CI green.

## Dependencies

None.
