# Lane L-SEMGREP-EIE — the 24 blocking Semgrep findings on EIE

- Implements: master assignment L-SEMGREP-EIE (2026-12-01) and M-SEMGREP
  ([`../DECISIONS.md`](../DECISIONS.md))
- Source of the set: `l9_ci semgrep run --required` plus `gate evaluate` at EIE
  `b74e799` (identical at `2d91395c`); no baseline, no waiver
- Forbidden: `nosemgrep`, path excludes, audit exceptions, baseline bumps,
  weakening a test, moving a literal into a variable only to dodge a rule
- Owner: pool B (`session_013kCcgL3tR9TEdq8tqHtjQg`); from 2026-12-02 B3
  (`session_0144YsS1yDgvJqLo2Nv7W5aJ`)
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

## Status (2026-12-02, pack update 11)

- PR 1 (marker, `tests/test_enrichment_sources.py:364`): #475 closed unmerged
  (gitleaks scans the PR's commit range, which kept its restored digests);
  replaced by #480, merged `7702425f`, audit PASS @ `60f96af0`.
- PR 2 (`test_gate_ingress.py` receiver shape): #471, merged `c0ac783`.
- The 3 digest rows (`tests/integration/test_converge_api.py:29`,
  `tests/test_pr22_converge_endpoint.py:28`, `tests/test_pr22_fields_endpoint.py:30`)
  move to [`SCAN-AUTH-hash-helper.md`](SCAN-AUTH-hash-helper.md) (H1).
- The 7 refused rows (SEMGREP-ROWS):

  | Row | Location | Rule | Verdict | Reason |
  |---|---|---|---|---|
  | R1, R2 | `tests/e2e/gate_loop/driver/gate_loop_driver.py:180` | gateclient-bypass-execute, httpx-direct-node-dispatch | blocking, reported | the negative-path driver must send packets that `GateClient` refuses by design and record Gate's status |
  | R3, R4, R5 | `tests/e2e/gate_loop/rail.py:1701`, `:1717`, `:1729` | hardcoded-peer-node-url | blocking, reported | restoring from a live-registry snapshot drops the check that Gate holds the compose-declared registration, weakening the test |
  | R6 | `tests/services/test_gate_registration.py:73` | hardcoded-peer-node-url | blocking | fixable only if the explicit-override branch of `build_node_registration` is covered by a named test; no other test sets `gate_internal_url` (EIE CTO check, 2026-12-02), so it stays |
  | R7 | `tests/services/test_gate_registration.py:141` | hardcoded-peer-node-url | blocking, reported | a frozen legacy record cannot be derived without comparing the code to itself |

- The upstream rule-narrowing request for R1-R5 and R7, carried by the master:
  [`../designs/l9-ci-core-rule-narrowing-request.md`](../designs/l9-ci-core-rule-narrowing-request.md).
