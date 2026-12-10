# VERIFY Phase V1 commitment

Lane `EIE-VERIFY`, campaign `eie-dn-dogfood`, per [PREREG.md](PREREG.md) Phase V1.
This file holds a commitment only. The answer (Q-E1 and Q-E2) and the salt stay with
the verifier, outside every repository, until reveal in `REVEAL.md` (Phase V2).

## Commitment (current)

```text
sha256 = 66d9293d553e849b34f9f5ad3e2d540f4a2298d56dc70b20b4731f769f9f010d
time   = 2026-12-04T23:10:02Z
```

## Superseded

```text
sha256 = a1932f77adadf3f70194cd2524a688b62d5ffc5548843ca9597a4d6584e0525e
time   = 2026-12-04T22:58:04Z
reason = S2c artifact revision 81d4138b clarified by CTO
```

The superseded commitment was made before any E2 output existed, as was this one.
Each commitment has its own salt. Both answers and both salts are revealed in
`REVEAL.md`, so either hash can be recomputed.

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
assert hashlib.sha256(salt + answer_bytes).hexdigest() == "66d9293d553e849b34f9f5ad3e2d540f4a2298d56dc70b20b4731f769f9f010d"
```
