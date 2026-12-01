# Lane DOC-gate-key — correct the `L9_GATE_SIGNING_KEY_IDS` settings comment

- Implements: M-DOC-GATE-KEY ([`../DECISIONS.md`](../DECISIONS.md)); finding 2 of
  [`../designs/gate-ingress-key-binding.md`](../designs/gate-ingress-key-binding.md)
- Status: merged `e79f12b` (#440)
- Merge method: squash, off `main`, not stacked

## Objective

The comment above `Settings.l9_gate_signing_key_ids` says that, unset in
staging/prod, the binding is "logged at error level". The code refuses to start
there (`app/middleware/gate_ingress.py`, `resolve_gate_key_binding` raises
`RuntimeError` before the server accepts connections). Make the comment state
the real behaviour.

## Scope

Comment text only. No code, default, behaviour or test change. The new text
states: comma-separated Gate key ids; `/v1/execute` refuses a packet signed
under any other id; in staging/prod an `hmac-sha256` Gate signature is also
refused; unset in staging/prod refuses startup; unset elsewhere runs the Gate
claim checks only and logs a warning. Point at
`app/middleware/gate_ingress.py` for the authority.

## Exclusive write paths

- `app/core/config.py` (the comment block above `l9_gate_signing_key_ids` only)
- one `CHANGELOG.md` entry

## Acceptance criteria

- `git diff` shows comment lines only in `app/core/config.py`.
- The comment matches `resolve_gate_key_binding` and
  `gate_ingress_violation` exactly.
- `make check` green; CI green.

## Dependencies

None.
