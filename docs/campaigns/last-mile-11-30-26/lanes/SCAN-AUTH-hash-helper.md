# Lane SCAN-AUTH-hash-helper — one API-key hashing path (H1)

- Implements: HELD-ITEMS (H1), M-475-NARROW, SEMGREP-ROWS
  ([`../DECISIONS.md`](../DECISIONS.md))
- Status: specced; the auditor's chassis review is the required gate
- Merge method: squash, off `main`, not stacked

## Objective

`app/core/auth.py` gains one `hash_api_key()` helper and it becomes the only
way the application hashes an API key. The three L-SEMGREP-EIE digest tests
derive their digests at run time through it, so no precomputed digest stays in
the tests.

## Scope

- `app/core/auth.py`: add `hash_api_key()`; the existing comparison path calls
  it; behaviour of authentication unchanged.
- The three hardcoded-credential rows of L-SEMGREP-EIE:
  - `tests/integration/test_converge_api.py:29`
  - `tests/test_pr22_converge_endpoint.py:28`
  - `tests/test_pr22_fields_endpoint.py:30`

  Each generates its key per run and derives the digest through
  `hash_api_key()`.

## Rules

- `app/core/auth.py` is chassis-owned and live (AGENTS.md: no auth change
  without review): the auditor's chassis review is a merge gate.
- The CodeQL alert on `auth.py` (`py/weak-sensitive-data-hashing`, #2) stays
  open and is reported; it is never dismissed.
- gitleaks scans the commit range: no commit may carry a literal digest.

## Exclusive paths

- `app/core/auth.py`
- the three test files above
- this spec (status lines)

## Acceptance

- One hashing path; the three Semgrep rows gone at the final head.
- Authentication behaviour unchanged (existing auth tests pass unmodified).
- gitleaks green; CodeQL alert #2 reported as open.
- CI green; auditor chassis review PASS at the final head.
