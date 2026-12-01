# Lane L-SEMGREP-EIE — the 24 blocking Semgrep findings on EIE

- Implements: master assignment L-SEMGREP-EIE (2026-12-01) and M-SEMGREP
  ([`../DECISIONS.md`](../DECISIONS.md))
- Source of the set: `l9_ci semgrep run --required` plus `gate evaluate` at EIE
  `b74e799` (identical at `2d91395c`); no baseline, no waiver
- Forbidden: `nosemgrep`, path excludes, audit exceptions, baseline bumps,
  weakening a test, moving a literal into a variable only to dodge a rule
- Owner: pool B (`session_013kCcgL3tR9TEdq8tqHtjQg`)
- Merge method: squash, off `main`, not stacked

## Triage (4 TRUE, 20 FP)

| Rule | Location | Verdict | Route |
|---|---|---|---|
| hardcoded-credential | `tests/integration/test_converge_api.py:29`, `tests/test_pr22_converge_endpoint.py:28`, `tests/test_pr22_fields_endpoint.py:30` | TRUE | PR 1: derive the hash at run time from a generated key |
| hardcoded-credential | `tests/test_enrichment_sources.py:364` | TRUE | PR 1: generated marker value |
| gateclient-bypass-execute | `tests/unit/test_gate_ingress.py` ×12 (:100 :107 :112 :117 :122 :128 :130 :132 :145 :252 :253 :260) | FP | l9-ci-core accepts as a rule candidate only if the receiver is provably `TestClient(...)`; PR 2 builds the TestClient in test scope or a fixture named `client` |
| hardcoded-peer-node-url | `tests/services/test_gate_registration.py:92` | FP | accepted as a rule candidate (assert comparand) |
| gateclient-bypass-execute, httpx-direct-node-dispatch | `tests/e2e/gate_loop/driver/gate_loop_driver.py:180` | FP | refused by l9-ci-core; stays blocking unless an honest code fix exists |
| hardcoded-peer-node-url | `tests/e2e/gate_loop/rail.py:1701, :1717, :1729`; `tests/services/test_gate_registration.py:73, :141` | FP | refused by l9-ci-core; stays blocking unless an honest code fix exists |

## Pull requests

1. Credentials (4 TRUE). If CodeQL flags `sha256` in the tests
   (`py/weak-sensitive-data-hashing`), stop and report; no suppression.
2. `test_gate_ingress.py` receiver shape. No assertion or request changes.
3. The 7 refused rows: per-row proposal to the EIE CTO first. A row with no
   honest fix stays blocking and is reported to the master.

l9-ci-core narrows its rule in one SDK routing-rule PR (tests first) and
re-scans at EIE's head when it lands.
