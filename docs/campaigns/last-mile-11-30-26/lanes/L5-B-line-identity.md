# Lane L5-B — PROCESSES `line_id` = Odoo material profile id

- Implements: Q1, Q-L5-1, M-CTX-4 exception, M-CLEANUP
  ([`../DECISIONS.md`](../DECISIONS.md))
- PR: #432, merged (`040dcee`)
- Merge method: squash

## Objective

Odoo and EIE must describe the same buyer line with the same CEG edge. Odoo
keys lines on its material profile id; EIE keyed them on `capability_id`.

## Scope

In the frozen PlasticOS shaper `app/engines/polymer_capability.py`, the line
key change only:

- `line_id` = bare decimal string of the profile's own `id` (int, or a digit
  string normalised as a string); bool, `False`, empty or anything else gives
  no id.
- `capability_id` is no longer a key and never reaches the wire.
- A profile without a usable `id` is skipped.
- A list is a profile list when any member carries `polymer` or `polymer_id`.
  When every profile is skipped, `processed_polymers` is omitted, never sent as
  `[]`. An admitted `[]` is still sent as `[]`.
- code, direction and form copying unchanged; non-PlasticOS domains untouched.

Legacy lines CEG stored under `capability_id` are cleaned up by Odoo's first
`observed` sync per facility (FROZEN v1 list semantics), a rollout
prerequisite the master tracks (M-CLEANUP).

## Exclusive write paths

- `app/engines/polymer_capability.py`
- `tests/unit/test_polymer_capability_producer.py`
- `tests/unit/test_eie_native_e5_shape_characterization.py` (updated for the
  key change only; sanctioned exception named in the PR)
- `docs/contracts/data/graph-schema.yaml` (approved addition: contract
  sentence)
- `tests/contracts/test_processes_line_identity_contract.py` (approved
  addition)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- `id` → `line_id` for int and numeric string; `capability_id` ignored.
- Profile without `id` skipped; all skipped → field omitted.
- Admitted `[]` → `[]`; wire-shaped list unchanged.
- Contract-Bound Change Gate and Review Signal green (contract file changed).
- `make check` green; CI green.

## Dependencies

None.
