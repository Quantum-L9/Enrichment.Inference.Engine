# Evidence

## Merge commits on `main`

| PR | Lane | Head | Merge commit |
|---|---|---|---|
| #432 | L5-B | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | `040dcee655364c612b844a0022114242de192634` |
| #435 | L5-D | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | `83f5dc388a76c45e6664e1b83433a546a615273c` |
| #436 | L5-A3 | `9797da85f20f5936f871c562e1b8496083598f38` | `2be0d2c72c308c098dac136a0ab49ccd5f607677` |
| #434 | L5-A2 | `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5` | `fcfdfd365b8bc669831b82378dbb5ec69fdd1fbe` |
| #437 | PACK | `5be714f96632ed9597ddc69ce043d284c3a68182` | `b30c6ce2c4d72d9b9aa9f4c023bc65efc29eb725` |
| #438 | L10-d | `939210c70f1c52abed8a52ffc955c7b31b9e7300` | `14155710738686b0492f5615e4a4e62d4e64b34e` |
| #439 | PACK-1 | `45ab9a5b4aefec878f6d09a66ee5ba46a4ac3c1e` | `aa5b766aa2aa41e9c3219768ddf68469a19a8d7a` |
| #440 | DOC-gate-key | `b81c935b2af8b66e919bb733aa7f26f14f926897` | `e79f12bba460b6e2ccfb5a173ba121589227a7eb` |
| #441 | L5-D2 | `45959324361245169f80a13e4159197b629f0e2f` | `268c7e848768575ff22b38b8e025a16ef4aca6ea` |
| #442 | PACK-2 | `f56669b2f5e22762ad5d9d3610dc8f687d9872f6` | `a8a35c3f3bd8778161bcd18c743050c9478f8922` |
| #443 | L10-e | `d18ff5ddff4ce3243a3271dacecef8b0b585062e` | `fb828b36d428fc393eb547a9ce72811a365ca601` |
| #444 | SWEEP-ID spec | `49837275dd66db7590343374c3d38fdf308fdcb5` | `74e73506f2347bffc2f5e2a3c59eacd4f9d107df` |
| #446 | PACK-3 | `ca1f8aee1ad9519ad81b961550ec44e242cd5704` | `dd84656dec445446edeb1d2ce371c8aa1a4901ae` |
| #445 | SWEEP-ID | `8a477af40a9204e39f94269efe0313c9b2d620a0` | `92ddf4cfcc9fa401bf932f08052726909725fa02` |
| #450 | OPENAPI-EXTRA | `aed778b128b0245ffbc4471ba19bda24abf8e9bf` | `613104a315c8e574ab0d2c0dbee7e5c018e5ba9b` |
| #449 | SYNC-ACK-A3 | `5dccf20e3ab59a6485a69b9db7e3b4198f0eccea` | `5fe35b9213ead8355861853c579afe82ff5f5db1` |
| #448 | L10-a | `336fede984f858a726979e38909628f56656a0f4` | `c6156ac7591c8d71fb9937bcaebbe744768633d7` |
| #447 | L10-c | `84c3a4f56eb0e5d6af3b760fbf39f4e45a00cb81` | `f661590b5946ba40868cf504db1599217856c06f` |
| #451 | PACK-4 | `8334d79950d96dcabf8e5ee9e2f06e55e5b7870d` | `3e5022941af375434326f893c78970b475301c86` |
| #452 | PACK-5 | `5188f6d3e57b1dcbd900b9a6c5380053fecfcd41` | `b5a0f93766f4772de8282f12e16349f010ce48f6` |

## CI runs on the ready-to-merge heads (GitHub Actions run ids)

| Head | Runs |
|---|---|
| `0d8d717` (#432) | CI Pipeline 46534362616; PR Pipeline (Full Gate) 46534362362 |
| `8815951` (#433) | CI Pipeline 46529060082; Organization CI (Core) 46529060184 |
| `3f81dc8` (#435) | CI Pipeline 46536694671; PR Pipeline (Full Gate) 46536694486 |
| `9797da8` (#436) | PR Pipeline (Full Gate) 46535939006; Organization CI (Core) 46535939403 |

## Combined-revision proofs (run by the EIE CTO)

Method: a local clone of EIE `main` with the listed heads merged (merge
commits local only, never pushed); `make check`; then
`pytest tests/unit tests/contracts tests/integration/test_cross_engine_native_release.py tests/integration/test_live_ceg_typed_row_contract.py`
with `CEG_REPO` and `CEG_PYTHON` set to a CEG `main` checkout and its own
virtual environment. The full local `make test` is NOT_RUN (governance gate;
accepted by the master, M-MERGE).

| Date | Revision | CEG | Result |
|---|---|---|---|
| 2026-11-30 | `main` `0220872` + #433 `8815951` + #432 `20afbfb` | `baf2859` (first run without `CEG_PYTHON`) | check pass; 3424 passed, 11 skipped, 1 failed (N-1, identical on `main`) |
| 2026-11-30 | `main` `0220872` + #432 `0d8d717` + #434 `c8418a4` (contains #433) + #435 `3f81dc8` + #436 `9797da8` (local merge `b9d0ef6`) | `baf2859` with `CEG_PYTHON` | check pass; 3546 passed, 1 skipped (hosted-only `test_native_yaml_integrity`), 5 failed (N-1, identical on `main`) |
| 2026-11-30 | unmodified `main` `0220872` | `baf2859` with `CEG_PYTHON` | the same 5 tests fail (baseline for N-1) |

| 2026-12-01 | #434 head `a4e9fe3` (contains `main` `2be0d2c` and #433 `8815951`; fast-forward, no local merge) | `baf2859` with `CEG_PYTHON` | check pass; 3555 passed, 1 skipped (hosted-only), 5 failed (N-1, identical on `main`) |

CI on #434 head `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5`: CI Pipeline
46547750177, PR Pipeline (Full Gate) 46547749930, Organization CI (Core)
46547750153, all success.

## 2026-12-01 proofs

| Date | Revision | CEG | Result |
|---|---|---|---|
| 2026-12-01 | `main` `b30c6ce` + #438 `939210c` (local merge, not pushed) | `baf2859` with `CEG_PYTHON` | `make check` pass (ruff, format, strict mypy, ratchet); 3579 passed, 1 skipped (hosted-only), 5 failed (N-1) |
| 2026-12-01 | unmodified `main` `b30c6ce` | `baf2859` with `CEG_PYTHON` | the same 5 N-1 tests fail (4 passed in those two files): #438 adds no failure |
| 2026-12-01 | #440 `b81c935` | n/a | comment only; text checked against `app/middleware/gate_ingress.py` `gate_ingress_violation`, `resolve_gate_key_binding`, `install_gate_only_ingress`; CI green (one cancelled `pr / body` run superseded by a successful re-run) |
| 2026-12-01 | L5-C local `ee411f2` | GATE `a39b1b65` | pair check fails: `Facility.line_provenance: sent by EIE, not declared by CEG`; `tests/unit` + `tests/contracts` 39 failed (all that one defect), 3522 passed. Same branch against a local, never-pushed CEG copy that adds only that property: 3561 passed, 2 skipped, 0 failed; N-1 47 passed (child-reported, not yet re-run by the CTO) |
| 2026-12-01 | `main` `a8a35c3` + #441 `4595932` + #443 `d18ff5d` (local merges, not pushed) | `baf2859` with `CEG_PYTHON` | `make check` pass; 3661 passed, 1 skipped (hosted-only), 5 failed (N-1, identical on `main`) |
| 2026-12-01 | `main` `fb828b3` + #445 `8a477af` + #446 `ca1f8ae` + #449 `5dccf20` + #450 `aed778b` (local merges, not pushed; only `CHANGELOG.md` auto-merged) | `baf2859` with `CEG_PYTHON` | `make check` pass; 3709 passed, 1 skipped (hosted-only), 5 failed (N-1, identical on `main`) |
| 2026-12-01 | `main` `613104a` + #449 `5dccf20` + #451 `8334d79` + #448 `336fede` + #447 `84c3a4f` (local merges, not pushed; no conflicts) | `baf2859` with `CEG_PYTHON` | `make check` pass; 3784 passed, 1 skipped (hosted-only), 5 failed (N-1, identical on `main`); the two new Tier 2 contract tests ran and passed (13 tests). Earlier heads #448 `f077f5e` / `6cf235f` and #447 `e2d9ef2` gave 3781 and 3784 passed with the same 5 N-1 |
| 2026-12-01 | `main` `3e50229` + #452 `5188f6d` + #453 `8de7f79` + #454 `fb7ae77` (local merges, not pushed) | `baf2859` with `CEG_PYTHON` | `make check` pass; 3851 passed, 1 skipped (hosted-only), 5 failed (N-1, identical on `main`) |
| 2026-12-01 | `main` `3e50229` + #452 `5188f6d` + #455 `b69a81f` + #454 `c9550af` (local merges, not pushed) | `296082d` (the L5-C GATE; CEG main after #612 and #611) with `CEG_PYTHON` and `L9_SEAM_CEG_ROOT` | `make check` pass; 3860 passed, 1 skipped (hosted-only), **0 failed**: the five N-1 tests pass (root cause: the EIE/CEG pair mismatch, resolved by EIE 0.6.3 with CEG #612) |
| 2026-12-01 | `main` `b5a0f93` + #455 `b69a81f` + #453 `666c497` + #454 `4f2d1bb` (local merges, not pushed) | `296082d` with `CEG_PYTHON` and `L9_SEAM_CEG_ROOT` | `make check` pass; 3879 passed, 1 skipped (hosted-only), 0 failed |
| 2026-12-01 | #455 `704da4e` vs audited `b69a81f` | n/a | EIE CTO (resume): a fresh merge of `main` `0ea87aa` into `b69a81f` gives a tree identical to `704da4e` (only `CHANGELOG.md` auto-merged; `git diff` empty). CEG `main` moved `296082d` → `0643b0f` → `8c1d2a5` by docs only (#613, #615, #620) |
| 2026-12-01 | #455 `704da4e` (contains `main` `0ea87aa`) | `8c1d2a5` (CEG main; docs-only delta from `296082d`) with `CEG_PYTHON` and `L9_SEAM_CEG_ROOT` | EIE CTO: `make check` pass (ruff, format, strict mypy, ratchet); 3816 passed, 1 skipped (hosted-only), 0 failed; N-1 passes |

## Audit verdicts (independent auditor session, M-AUDITOR-SESSION)

| PR | Head | Auditor | Verdict | Findings / audit PR |
|---|---|---|---|---|
| #453 | `8de7f790f0ac6522318ad3f2967648d0cc723ac8` | `session_017xwbxxZDpEKKa4p9v1442i` | FAIL | `_capture_cut` excluded any name withheld in any pass; red test `test_finding_v2_captures_a_value_a_later_pass_admitted_after_an_earlier_withhold` in #456 (`audit/453-8de7f79`, into the lane branch). Builder fix `666c497`; re-audit pending |
| #455 | `b69a81f2ed15e72d9768e87b9560bc50386645c0` | `session_017xwbxxZDpEKKa4p9v1442i` | PASS | none; 12 decisions CARRIED; pair record reproduced by the tool (exit 2, diagnostic, `release_ready: false`) |
| #454 | `e24a5e38e6cc804fc3b58f62fda83470f626ae7e` | `session_013kCcgNtpJFHes6HUaTdLPx` | FAIL | forged extension mark (admitted `X_provenance`); audit PR #464 |
| #459 | `41967530a14d86ac65f61be86399214bd690cd5d` | `session_013kCcgNtpJFHes6HUaTdLPx` | PASS | none; source question then ruled by M-XCONF, re-audit due at the post-ruling head |
| #455 | `704da4e696725ae95d5817e5e19056634e831bf2` | `session_013kCcgNtpJFHes6HUaTdLPx` | PASS | none; restated on tree identity with `b69a81f` + `0ea87aa` |
| #466 | `d3b1baf9c75516f344a284e65efa15b812efe99e` | `session_013kCcgNtpJFHes6HUaTdLPx` | PASS | F4 fixed; merged at `58335d24` (head moved only by auditor PR #467) |
| #471 | `6ba3f6f42a68f6ec20c43fc3d6f818c046503c6d` | `session_013kCcgNtpJFHes6HUaTdLPx` | PASS | none; live head `9faec330` is a pure merge of it with main `717a1a08` |
| #473 | `c7debdf7ec40b70b5c7ee30ff5834de40f5edbe6` | `session_013kCcgNtpJFHes6HUaTdLPx` | FAIL | non-hashable probe outcome raised TypeError; 32 tests encode the pre-guard contract; consequence text not in the first lines; auditor helper defect (all four fixed by the builder) |
| #473 | `1ff43d18f3362a0de68ce6212047a873bffb0ad5` | `session_013kCcgNtpJFHes6HUaTdLPx` | FAIL | a deferred version does not hold back a newer version of the same entity (red tests in #474); final head `8ee0a828` NOT re-audited (halt) |
| #475 | `f3b35fea563e6ec80528fe862fc01594e63cc977` | `session_013kCcgNtpJFHes6HUaTdLPx` | FAIL | gitleaks: 3 hits from restoring the precomputed digests; PR body does not state the digest findings as open |

## Semgrep acceptance re-scan (l9-ci-core, read-only)

At EIE `main` `717a1a08fc271ee1a549564b571051045fc7fdec` with SDK `main` `e9407b71054e` (l9-ci-sdk#153 merged),
Core `af950848` policy and identity map, semgrep 1.186.0, no baseline or waivers: **24 → 11 blocking**.
The 13 accepted candidates are gone (12 `test_gate_ingress.py` TestClient calls, `test_gate_registration.py:92`).
Remaining: 4 TRUE hardcoded-credential rows (`tests/integration/test_converge_api.py:29`,
`tests/test_enrichment_sources.py:364`, `tests/test_pr22_converge_endpoint.py:28`,
`tests/test_pr22_fields_endpoint.py:30`) and 7 refused rows (`tests/e2e/gate_loop/driver/gate_loop_driver.py:180` ×2,
`tests/e2e/gate_loop/rail.py:1701, :1717, :1729`, `tests/services/test_gate_registration.py:73, :141`). EIE's nightly
scan reflects it only after Core's SDK pin advances to `e9407b71`.

## Pack update 11 (2026-12-02)

- #480 (L-SEMGREP-EIE PR 1, replaces #475): head `60f96af067c145efe9e03117691fec91aaee4367`,
  merged `7702425f2327712edd23412f7efa6a91f1ec87e5`; CI at the head 49 success, 0 failed;
  audit PASS: https://github.com/Quantum-L9/Enrichment.Inference.Engine/pull/480#issuecomment-7333294780
- #455 (L5-C) N-1 pair tests against CEG `1f849d2`: 8/8 pass on the lane branch at
  `e20ee0e8fc9f3f352d0d37769194cd4f09fc5fd1`; 4/8 on `main` `c0ac783` (`KeyError 'approvals'`);
  delta audit PASS: https://github.com/Quantum-L9/Enrichment.Inference.Engine/pull/455#issuecomment-7333139941
- G8 split source: Core nightly issue #379, night commit `3e502294`; the live code-scanning API refuses
  this campaign (403), so SCAN-WF and SCAN-TEST copy their alert lists from the issue body.
- Required Semgrep re-run (`l9-ci`, Core `02f74d277f62`, `ci_fast`, no waivers) over 1056 files at
  `main` `c0ac783`: 12 blocking (the 4 TRUE hardcoded-credential rows, the 7 refused rows, and
  `test_gate_registration.py:92`, which clears once Core's SDK pin reaches `e9407b71`); at #480's head
  11, 0 new (the marker row gone).
