# Lane L5-A3 — reject a non-boolean `syncobserved` at publication

- Implements: follow-up of L5-A, approved by the EIE CTO within the approved
  L5 design ([`../DECISIONS.md`](../DECISIONS.md) M-APPROVE)
- PR: #436, merged (`2be0d2c`)
- Merge method: squash

## Objective

`sync_field_set` already fails closed on a mistyped `syncobserved`, but a spec
carrying one would still be accepted at publication. Refuse it there.

## Scope

A property declaration with `syncobserved` must carry a JSON boolean; any other
type is a publication-time schema error naming the property path. Absence stays
valid. `sync_field_set.py` is unchanged (defence in depth).

## Exclusive write paths

- `app/engines/domain_spec_schema.py`
- `tests/contracts/test_domain_spec_syncobserved_contract.py`
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- `true` / `false` accepted; absent accepted; `"false"`, `0`, `null` rejected
  with the path in the message.
- The published PlasticOS revision and all test cartridges still validate.
- `make check` green; CI green.

## Dependencies

None.
