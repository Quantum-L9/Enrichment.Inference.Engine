# Lane SCAN-TEST — test-fixture secrets and CodeQL test highs

- Implements: SCAN-55 ([`../DECISIONS.md`](../DECISIONS.md)); not
  release-blocking (REL-SCAN-BLOCK)
- Status: specced; dispatched after L-SEMGREP-EIE settles
- Merge method: squash, off `main`, not stacked

## Objective

Remove the 19 test-only findings by generating test values at run time and
fixing the test code CodeQL flags, the same pattern L-SEMGREP-EIE used for the
never-logged marker (#480).

## Source

Core nightly issue #379 (night 2026-12-01, commit `3e5022941af3`); the
code-scanning API refuses this campaign (403).

## Scope: 19 alerts

Fixture secrets (14):

| Alert | Rule | Path |
|---|---|---|
| #1775, #1776, #1777 | `generic-api-key` | `tests/contracts/tier2/test_phase5_readiness_validation.py` |
| #1778, #1779 | `generic-api-key` | `tests/integration/test_gap_fixes.py` |
| #1781 | `generic-api-key` | `tests/integration/test_converge_api.py` |
| #1782 | `generic-api-key` | `tests/services/test_gate_registration.py` |
| #1783 | `generic-api-key` | `tests/test_api.py` |
| #1784 | `generic-api-key` | `tests/test_pr22_fields_endpoint.py` |
| #1785 | `generic-api-key` | `tests/test_pr22_converge_endpoint.py` |
| #1787 | `generic-api-key` | `tests/test_rate_limiter.py` |
| #1788 | `generic-api-key` | `tests/unit/test_score_api_compare_explain.py` |
| #1786 | `l9-api-key-assignment` | `tests/unit/test_odoo_cross_repo_contract.py` |
| #1780 | `l9-neo4j-password-assignment` | `tests/integration/test_observed_relationship_producer.py` |

CodeQL test highs (5):

| Alert | Rule | Path |
|---|---|---|
| #1769 | `py/overly-permissive-file` | `tests/unit/test_native_descriptor_cleanup.py` |
| #1770, #1771 | `py/overly-permissive-file` | `tests/integration/test_native_domain_publication.py` |
| #3 | `py/incomplete-url-substring-sanitization` | `tests/test_field_classifier.py` |
| #4 | `py/incomplete-url-substring-sanitization` | `tests/contracts/test_agent_tool_contracts.py` |

## Rules

- Per-run generation (`secrets.token_hex` or equivalent), as in #480; no
  literal moved into a variable only to dodge a rule; no dismissals,
  allowlists, `nosemgrep` or excludes; no assertion weakened.
- The three API-key digest rows of L-SEMGREP-EIE are not here: they go through
  `app/core/auth.py` in [`SCAN-AUTH-hash-helper.md`](SCAN-AUTH-hash-helper.md).
  Where an alert in this list sits in one of those three files, the lane
  coordinates with SCAN-AUTH and does not hardcode or hash a key in the test.
- gitleaks scans the PR's commit range: no commit in the branch may carry a
  flagged literal, even transiently.

## Exclusive paths

The 15 test files above.

## Dependencies

- After L-SEMGREP-EIE settles; coordinates with SCAN-AUTH on
  `tests/integration/test_converge_api.py`, `tests/test_pr22_converge_endpoint.py`
  and `tests/test_pr22_fields_endpoint.py`.

## Acceptance

- Each alert removed by a code change, or stated as open with the reason.
- gitleaks, CodeQL and the required Semgrep honest at the final head.
- CI green; independent audit PASS at the final head.
