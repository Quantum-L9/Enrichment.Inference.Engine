# Lane EIE-B7-PERPLEXITY (campaign EIE-CEG-CONV)

Brief-SHA256: d47c73182f13672a49aac3331fdca85c690ea85e907f0a1d7b3ef2f59cedb9d1

- CTO: session_013kCcgMyT55Dbib5ccxKP5R (CTO-INTELLIGENCE2), assignment CTO ASSIGN [S-4]. The master approved the lane on 2026-12-09.
- Builder: a Claude coding-agent session, no PEC (operator decision ECC1).
- Repository: Quantum-L9/Enrichment.Inference.Engine. Base: `main` @ `98bfd91cca89762e3f5e0bb1d70a887601db48d2`.
- Brief SHA-256: the value above is the CTO's. **Recomputing it from the brief as relayed to the builder did not reproduce it.** The builder got `b1b531ad…c290` (UTF-8, LF, final newline). Variants without the final newline and with `&lt;`/`&gt;` entities also differ. The same method reproduced the CTO's hash for this builder's two previous briefs ([S-1], [S-3]), so the stored text and the relayed text probably differ by some byte. Reported to the CTO; it does not block the lane.
- Mode: coding-agent mode was bound in this checkout before any change. It reported `ACTIVE`, with `l9.projection/coding-agent-execution@1` `ADMITTED_AND_CURRENT`.

## Objective

Register item B7 (ADV-DIGEST D26, routed as `Q-SECTRIAGE`) names three broad
`except` handlers. EIE #572 (`8f0627e9`) narrowed two of them:
`tools/audit_engine.py:288` and `chassis/middleware.py:32`. This lane resolves the
third, `perplexity_client.py:36`, which is ambiguous because two files share that
name.

## Which `perplexity_client.py` D26 means

**Decision: `odoo_modules/plasticos_research_enrichment/models/perplexity_client.py`.**

1. **D26's source text.** D26 is an advisory digest item. Its record is
   `docs/campaigns/eie-domain-neutral-dogfood-12-04-26/CLOSEOUT.md:53-57`:
   "3 broad `except` handlers: `tools/audit_engine.py:288`, `chassis/middleware.py:32`
   and `perplexity_client.py:36`". It is routed as `Q-SECTRIAGE` in `DECISIONS.md:77`
   and `decisions.json:467`.
2. **What the digest's line numbers point at.** All three files are read at the commit
   that wrote CLOSEOUT, `a5fd64ca` (2026-12-05, #564):

   | D26 citation | Line at `a5fd64ca` | Owning broad handler |
   |---|---|---|
   | `tools/audit_engine.py:288` | `try:` | `except Exception:` at 290 |
   | `chassis/middleware.py:32` | `try:` | `except Exception:` at 37 |
   | `perplexity_client.py:36`, Odoo client | `try:` (inside `for attempt in range(3):` at 35) | `except Exception:` at 47 |
   | `perplexity_client.py:36`, `app/services/` | `import re` | none |

   The digest cites the `try:` that owns a broad handler. At line 36 only the Odoo
   client has one. The app client's line 36 is an import, and its broad handlers sit
   at other lines (259 and 314 on `main`). History: the Odoo file is unchanged
   between `a5fd64ca` and the base, apart from this lane's edit. Its last earlier
   commit is `ce33f295` (2026-11-11). Its handler has been broad since the addon was
   added (`a79602ae`, 2026-03-31, where it was line 43).
3. **Runtime reachability.**
   - The Odoo client is imported only inside its addon (`models/__init__.py:6`,
     `models/async_runner.py:6,23`).
   - The addon's manifest says `installable: False`, which
     `tests/unit/test_audit_ownership_and_assembly.py:237-247` pins. It is reference
     source, not a deployed module.
   - No `app/` module imports it.
   - The app client is the live path (`enrichment_orchestrator` → `query_perplexity`).

   Reachability therefore does not decide D26's meaning; the line evidence above
   does. The narrowing is safe either way, because the addon does not run.
4. **The app client is out of scope.** Its two broad handlers are not D26's
   citation, and both re-raise:
   - `app/services/perplexity_client.py:259`, the retry loop, re-raises after the
     last attempt.
   - `:314`, the circuit-breaker wrapper, logs, records a failure and re-raises.
     SCAN-72 already judged it a non-defect and pinned its behaviour
     (`tests/unit/test_scan72_broad_except.py`).

   Neither is changed.

## Write paths

| Path | Change |
|---|---|
| `odoo_modules/plasticos_research_enrichment/models/perplexity_client.py` | the one `except` clause narrowed, plus its justification comment |
| `tests/unit/test_perplexity_broad_except.py` | added: 19 tests |
| `docs/campaigns/EIE-CEG-CONV/lanes/EIE-B7-PERPLEXITY.md` | this spec |

- **No ledger.** #572 kept no broad-except ledger or boundary file. Its convention
  was to narrow the tuple in place, add a unit test, and add a tier2 contract test
  because `chassis/` is contract-bound. This site is narrowed rather than kept as a
  boundary, so no `# noqa: BLE001` marker applies.
- **No tier2 co-change.** `odoo_modules/` is not among the contract-bound prefixes
  in `.github/workflows/l9-constitution-gate.yml:128-134` (`app/api/v1/`,
  `app/agents/`, `app/engines/`, `app/services/`, `chassis/`).
- **No CTO-QUESTION was needed.** The other two B7 sites and `app/` are untouched.

## The narrowing and its justification

Before: `except Exception:`, so every failure was retried and, after three attempts,
replaced by `RuntimeError("Perplexity API failure after 3 attempts")`.

After: `except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):`

| Type | Raised by the guarded block when | Evidence (installed httpx 0.28.1) |
|---|---|---|
| `httpx.HTTPError` | `client.post` fails (connect, read, timeout, protocol, redirect, decoding), or `response.raise_for_status()` sees a 4xx or 5xx | `TransportError`, `TimeoutException`, `NetworkError`, `ProtocolError`, `DecodingError`, `TooManyRedirects` and `HTTPStatusError` all subclass `HTTPError` (MRO read from the installed package) |
| `ValueError` | `response.json()`, which is `jsonlib.loads(self.content)`, or `json.loads(content)`, gets text that is not JSON or not UTF-8 | `json.JSONDecodeError` and `UnicodeDecodeError` are `ValueError` subclasses |
| `KeyError` | the reply lacks `choices`, `message` or `content` | dict indexing |
| `IndexError` | `choices` is empty | list indexing |
| `TypeError` | `choices` is null, the body is not an object, or `content` is null or not a string (`json.loads(None)`) | subscripting `None`; `json.loads` of a non-string |

Unchanged:
- retry count;
- backoff with jitter;
- the 120 s timeout;
- the return value;
- the final `RuntimeError` after three failed attempts.

Now propagating on the first attempt, the original exception rather than a
`RuntimeError`: anything outside the tuple. That covers `AttributeError`,
`NameError`, `httpx.InvalidURL` (an `Exception`, not an `HTTPError`) and any other
defect. `asyncio.CancelledError` was never caught (it is a `BaseException`), and
still is not.

**Decision D1 — `TypeError` stays caught.** The brief names `TypeError` as an example
of a programming error. In this block, though, a provider reply whose `choices` or
`content` is null raises exactly `TypeError`, and the old code retried that. Dropping
it would make a bad provider reply crash on the first attempt, a behaviour change the
non-goals forbid. The guarded block holds only `httpx` calls, dict and list indexing
and `json.loads`, so a `TypeError` from a code defect there is unlikely. The
propagation proof therefore uses `AttributeError`, `NameError`, a `RuntimeError`
subclass and `httpx.InvalidURL` instead.

## Acceptance criteria

1. The ambiguity is resolved with evidence: D26's text, the history at the cited line,
   and runtime reachability. See the section above.
2. Each broad handler in scope is narrowed, with each type justified.
3. A test proves the narrowed site:
   - every expected failure is still retried, then raises the same `RuntimeError`;
   - a programming error propagates.
4. `make test-fast` passes locally, with the new tests selected and run.
5. Every check on the PR head is green except SonarCloud (l9-ci-core#472).

## Verification (this session)

| Command | Result |
|---|---|
| `TESTING=true PYTHONPATH=. .venv/bin/python -m pytest -q tests/unit/test_perplexity_broad_except.py` | `19 passed` |
| The same 19 tests against the **original** handler (`git show HEAD:<file>`, restored afterwards) | `5 failed, 14 passed`. The 4 programming-error cases and the source check fail. All 11 expected-failure cases, plus the recover and first-success cases, pass, so behaviour is preserved. |
| `ruff check`, `ruff format --check`, `mypy` on the changed files | clean |
| `make test-fast` | see the "make test-fast" section below |

## make test-fast

`make test-fast` (`repo-test-fast`) was run on tree `ddd4a714` with the repo
`.venv` (Python 3.12):

- Result: `7019 passed, 3 skipped, 18 warnings in 235.92s`, then
  `PR-fast: tests=7022 passed=7019 skipped=3`, exit 0.
- The selected and run line was `tests/unit/test_perplexity_broad_except.py ...................`:
  19 tests, all run and passed, none skipped.
- The 3 skips are existing tests, not part of this lane.
