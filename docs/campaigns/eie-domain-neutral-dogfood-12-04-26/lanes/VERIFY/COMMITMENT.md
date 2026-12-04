# VERIFY Phase V1 commitment

Lane `EIE-VERIFY`, campaign `eie-dn-dogfood`, per [PREREG.md](PREREG.md) Phase V1.
This file holds a commitment only. The answer (Q-E1 and Q-E2) and the salt stay with
the verifier, outside every repository, until reveal in `REVEAL.md` (Phase V2).

## Commitment

```text
sha256 = a1932f77adadf3f70194cd2524a688b62d5ffc5548843ca9597a4d6584e0525e
time   = 2026-12-04T22:58:04Z
```

## Rule

- `commitment = sha256(salt ‖ answer_bytes)`, hex lowercase.
- `salt`: 32 random bytes from `os.urandom`. Revealed as 64 lowercase hex characters;
  the raw 32 bytes, not the hex text, are concatenated.
- `‖`: byte concatenation, salt first, no separator.
- `answer_bytes`: the answer object as canonical JSON, encoded UTF-8:
  keys sorted at every level, no whitespace (separators `,` and `:`), non-ASCII left as
  UTF-8 (no `\u` escaping). In Python:
  `json.dumps(answer, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`.

## Recompute at reveal

```python
import hashlib, json
salt = bytes.fromhex(SALT_HEX)
answer_bytes = json.dumps(ANSWER, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
assert hashlib.sha256(salt + answer_bytes).hexdigest() == "a1932f77adadf3f70194cd2524a688b62d5ffc5548843ca9597a4d6584e0525e"
```
