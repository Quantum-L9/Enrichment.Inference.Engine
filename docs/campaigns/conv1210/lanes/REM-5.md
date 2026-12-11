# Lane REM-5 EIE-GITLEAKS-FIXTURES — synthetic test secrets flagged by gitleaks (campaign conv1210-rem)

Brief-Kind: builder

## CONTEXT

Overnight remediation campaign. EIE nightly-findings issue #379 (scanned 54654027; HEAD has no source change since)
reports gitleaks error findings on synthetic test fixtures:

- alerts 1775-1777: `tests/contracts/tier2/test_phase5_readiness_validation.py:19-22` ("phase5-fixture")
- alerts 1778, 1779: `tests/integration/test_gap_fixes.py:132` ("pplx-test-key-abc123")
- alert 1780: `tests/integration/test_observed_relationship_producer.py:77` (`os.environ.get`, no literal)
- alert 1786: `tests/unit/test_odoo_cross_repo_contract.py:201` ("cross-contract-probe")

EXCLUDED — do not touch: alerts 1781/1784/1785/1787/1788, the `_TEST_API_KEY_HASH` sha256 literals in
test_converge_api.py, test_pr22_*, test_rate_limiter.py and test_score_api_compare_explain.py. These fall under the
settled H1-AMEND / M-475-NARROW disposition: a runtime hash trips CodeQL `py/weak-sensitive-data-hashing`. Do not
reopen EIE's withdrawn auth refactor.

## SCOPE

Write: Quantum-L9/Enrichment.Inference.Engine — the 4 test files above, plus the lane spec.

Non-goals:

- no gitleaks allowlist or ignore file (that would be a suppression) unless the CTO rules otherwise;
- no test weakening;
- no change to the auth-digest tests or `app/core/auth.py`.

Stacking base: origin/main.

## SPEC

- Spec file: `docs/campaigns/conv1210/lanes/REM-5.md` (this file; first commit)
- F1: each flagged fixture value is derived at test runtime without hashing a key — for example
  `secrets.token_hex()`, or a constructed string that does not match the gitleaks key patterns. The tests assert
  exactly the same behaviour as before.
- F2: run gitleaks locally over the changed files with the org's central config (from l9-ci-core) or the repo's
  config, and show 0 findings in the PR body. If you cannot obtain the config, state the rule ids and why each
  changed line no longer matches.
- F3: alert 1780 (`os.environ.get`, no literal) may be a scanner-rule false positive. If no code change can clear
  it without contortion, leave it and report it as EXTERNAL (scanner policy) in the PR body.
- F4: the targeted tests pass; required CI is green and the PR is mergeable clean.

## PUBLISH

Scoped commits, then `l4_local.py authorize-release`, then (as a separate call) `PR_REMEDIATE=0 make pr`. Write a
ready-to-merge CTO-STATUS line with the PR and head, then an idle line.
