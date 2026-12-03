# Lane SCAN-AUTH — one API-key hashing path (H1)

- Decision: HELD-ITEMS H1 = A; AUDIT-FLOW applies
- Spec: the EIE CTO's CTO ASSIGN SCAN-AUTH brief (2026-12-02), section below
  unchanged (SPEC-IN-PR: the spec ships with the code)
- Repo `Quantum-L9/Enrichment.Inference.Engine`. Branch
  `scan-auth/hash-api-key-helper`, cut off current `origin/main` (`5277b04f` or
  later). Squash, not stacked. PR opened only on `GATE SCAN-AUTH`.

## Scope note (master, 2026-12-02 14:17Z)

`tests/services/test_gate_registration.py:43` carries the same
`sha256("pass")` digest literal
(`API_KEY_HASH: "d74ff0ee…e8f1"`) in its module environment. It is to be
derived at run time with `hash_api_key` from a generated key, the same
approach as the three tests in this PR. It is outside this lane's exclusive
paths, so it is recorded here and not changed in this PR. In that file the
value only satisfies settings: no request sends an `X-API-Key`.

## Spec

- Add ONE helper hash_api_key(key: str) -> str in app/core/auth.py and make it the only path that hashes an API key: the inbound check in auth.py uses it, and the stored-hash comparison stays hmac.compare_digest. Behaviour is byte-for-byte unchanged: same digest algorithm and encoding as today, and no change to who is authorised.
- The 3 digest tests derive their expected digest at run time from a generated key through the helper: tests/integration/test_converge_api.py:29, tests/test_pr22_converge_endpoint.py:28, tests/test_pr22_fields_endpoint.py:30. Never hard-code a digest literal; gitleaks must stay green.
- A unit test pins hash_api_key against the existing behaviour (the current inline hashing on a known input).
- app/core/auth.py is a CHASSIS module (INV-ARCH-03; AGENTS.md:251, no change to authentication logic without review). Keep the change a pure extraction, and state that in the PR body. The auditor's chassis review is the required gate.
- The CodeQL alert py/weak-sensitive-data-hashing on auth.py stays OPEN and is reported in the PR body: the key is high-entropy random, it is not dismissed, and it is not suppressed.
- CHANGELOG entry if the repo's rules require one.
- Exclusive paths: app/core/auth.py, the 3 test files above, one new unit test file, CHANGELOG.md.
Run the targeted tests plus ruff and strict mypy. When GATE arrives, publish with PR_REMEDIATE=0 make pr and drive it to ready-to-merge.
