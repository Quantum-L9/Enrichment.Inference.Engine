# Lane L10-d — `graphonly: true` declaration key

- Implements: M-L10-GO D10-3 ([`../DECISIONS.md`](../DECISIONS.md))
- Status: dispatchable (no open question)
- Merge method: squash, off `main`, not stacked

## Objective

A domain declaration can mark a property graph-only: EIE may enrich it and
sync it to CEG, but it is never a CRM-mapped field.

## Scope

- Accept `graphonly` on a property declaration at publication; it must be a
  JSON boolean (any other type is a schema error naming the path).
- A pure, generic helper (no field, node or domain name in core) that returns
  the set of graph-only properties of a node's declaration, for L10-a and
  L10-e to consume.
- The key is EIE-only; confirm it is not part of the typed shape the pair check
  compares (`app/engines/domain_spec_compatibility._shape_defects`).
- Document the key in `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`.

Non-goals: no change to planning, sync, or any domain spec revision.

## Exclusive write paths

- `app/engines/domain_spec_schema.py`
- `app/engines/spec_types.py` (helper only)
- `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`
- `tests/contracts/test_domain_spec_graphonly_contract.py`
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- `true` / `false` / absent accepted; `"true"`, `1`, `null` rejected with the
  path.
- The helper returns exactly the declared graph-only properties; none when
  absent.
- The published PlasticOS revision and every test domain still validate.
- `make check` green; CI green.

## Dependencies

None.
