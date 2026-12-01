# Lane SCAN-72 — code-scanning alerts on `app/`

- Implements: M-SCAN72 ([`../DECISIONS.md`](../DECISIONS.md))
- Status: approved (M-SCAN72), released by the master for `app/` first;
  dispatchable off `main`
- C-13: touches no C-13 file unless a finding is in one, in which case the PR
  names every C-13 file
- Merge method: squash, off `main`, not stacked

## Source

Core's nightly central scan reports 541 open code-scanning alerts for EIE
(issue #379, night 2026-12-01, commit `3e5022941af3`). 469 are on
`.l9/runtime/sdk/**`, which EIE does not track (routed to the Core CTO
by the master; 426 under `.l9/runtime/sdk/venv/**` and 43 under
`.l9/runtime/sdk/source/**`). Of the 72 on EIE files, 17 are in `app/`. The code-scanning
API returns 403 to every session, so the list below is copied from issue
#379's body, which names every alert by number, rule and path.

## Scope: 16 alerts in `app/` (the 17th is chassis-owned)

| Alert | Rule | Severity | Path |
|---|---|---|---|
| #923, #924, #925, #926 | `py/path-injection` | high | `app/engines/domain_yaml_reader.py` |
| #1768 | `py/overly-permissive-file` | high | `app/services/domain_spec_workflow.py` |
| #1260 | semgrep `insecure-file-permissions` | warning | `app/services/domain_spec_workflow.py` |
| #1261 | `L9-PYTHON-BROAD-EXCEPT` | note | `app/services/domain_spec_workflow.py` |
| #1269 | `L9-PYTHON-BROAD-EXCEPT` | note | `app/main.py` |
| #1262 | `L9-PYTHON-BROAD-EXCEPT` | note | `app/services/anthropic_client.py` |
| #1266 | `L9-PYTHON-BROAD-EXCEPT` | note | `app/services/inference_rule_registry.py` |
| #1268 | `L9-PYTHON-BROAD-EXCEPT` | note | `app/services/openai_client.py` |
| #1259 | `L9-PYTHON-BROAD-EXCEPT` | note | `app/services/perplexity_client.py` |
| #1729 | Bandit B101 (assert) | note | `app/engines/converge_request_v2.py` |
| #1730 | Bandit B105 (hard-coded password string) | note | `app/services/simulation_bridge.py` |
| #1731, #1732 | Bandit B311 (non-crypto random) | note | `app/services/simulation_bridge.py` |

Not in this lane: #2, `py/weak-sensitive-data-hashing` (high),
`app/core/auth.py`. That file is live: `app/main.py`, `app/api/v1/converge.py`,
`discover.py`, `fields.py` and `app/score/score_api.py` import it. It declares
itself a CHASSIS module (auth is chassis-owned, INV-ARCH-03), and AGENTS.md:251
forbids changing authentication logic without review. It hashes the inbound
API key with SHA-256 and compares it with `hmac.compare_digest` against a
stored hash. Whether that alert is a defect is a chassis and operator
decision (OPEN_QUESTIONS SCAN-AUTH), not this lane's.

## Rules for every alert

1. Classify each alert as a real defect or a non-defect, with the evidence:
   the code path, the input that reaches it, and what an attacker controls.
2. A real defect is fixed in code, failing test first. The auditor writes the
   failing test wherever the behaviour is testable (path traversal through
   `domain_yaml_reader`, file modes in `domain_spec_workflow`, the broad
   excepts' error handling).
3. A non-defect is fixed so that the rule no longer matches it, or reported
   with its evidence. Examples: an `assert` the optimiser would strip, or
   random numbers in a simulation that are not security-relevant. Nothing is
   dismissed in code scanning, and no waiver is written, by any session.
4. A broad `except` stays only where its failure is logged, and narrowed
   otherwise. No behaviour change hides an error.

## Exclusive write paths

- the nine `app/` files in the table, and no others:
  `app/engines/domain_yaml_reader.py`, `app/services/domain_spec_workflow.py`,
  `app/main.py`, `app/services/anthropic_client.py`,
  `app/services/inference_rule_registry.py`, `app/services/openai_client.py`,
  `app/services/perplexity_client.py`, `app/engines/converge_request_v2.py`,
  `app/services/simulation_bridge.py` (not `app/core/auth.py`). `app/main.py`
  is a C-13 file, so a change to it names every other C-13 file
- `tests/unit/test_scan72_*.py`
- one Tier 2 contract test under `tests/contracts/`
  (`tests/contracts/tier2/test_scan72_domain_path_contract.py`) for the
  `app/engines/` changes. The Contract-Bound Change Gate requires a contract
  companion for `app/engines/` changes, as it did for L10-c (M-L10C-SCOPE).
  If the gate also asks for a contract document, use the existing one that
  governs domain spec loading, limited to one sentence on path containment.
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Every one of the 16 alerts is either fixed (red test on `main`, green on the
  branch) or reported as a non-defect with evidence in the PR body.
- `py/path-injection`: a path component that is `.` or `..`, an absolute path,
  or a symlink resolving outside the domain root is refused, and a test proves
  it. A legal id under `TENANT_ID_PATTERN` (`^[a-z][a-z0-9.-]{2,62}$`, which
  admits ids such as `a..b`) still loads, and a test proves that too. Check
  path components, never substrings.
- File permissions: files are written with modes no wider than the code needs
  (no world-writable), and a test proves it.
- Before merge: `make check` green; scoped pytest green; CI green.
- After merge (not a merge gate, because Core's nightly scans `main`): the
  next Core nightly shows the fixed alerts closed, read from issue #379, and
  the result is recorded in this pack.

## Inventory outside `app/` (55 alerts; no lane yet)

| Count | Rule (severity) | Paths |
|---|---|---|
| 12 | semgrep `generic-api-key` (error) | `tests/contracts/tier2/test_phase5_readiness_validation.py` ×3; `tests/integration/test_converge_api.py`; `tests/integration/test_gap_fixes.py` ×2; `tests/services/test_gate_registration.py`; `tests/test_api.py`; `tests/test_pr22_converge_endpoint.py`; `tests/test_pr22_fields_endpoint.py`; `tests/test_rate_limiter.py`; `tests/unit/test_score_api_compare_explain.py` |
| 9 | Bandit B603 (note) | `.github/scripts/classify_pr.py`; `local_pr_pipeline/run_pr_select_gates.py`; `scripts/check_domain_compatibility.py` ×2; `scripts/l9_contract_control.py`; `scripts/pr_review_gate.py`; `scripts/validate_phase5_readiness.py`; `scripts/validate_sdk_pin.py`; `tools/ai_review.py` |
| 8 | Bandit B404 (note) | the same scripts as B603, one each |
| 6 | CodeQL `actions/missing-workflow-permissions` (medium) | `.github/workflows/l9-constitution-gate.yml` ×3; `.github/workflows/l9-contract-control.yml` ×3 |
| 3 | Bandit B607 (note) | `scripts/check_domain_compatibility.py`; `scripts/l9_contract_control.py`; `tools/ai_review.py` |
| 3 | CodeQL `py/overly-permissive-file` (high) | `tests/integration/test_native_domain_publication.py` ×2; `tests/unit/test_native_descriptor_cleanup.py` |
| 3 | `L9-PYTHON-BROAD-EXCEPT` (note) | `chassis/middleware.py`; `odoo_modules/plasticos_research_enrichment/models/perplexity_client.py`; `tools/audit_engine.py` |
| 2 | CodeQL `py/incomplete-url-substring-sanitization` (high) | `tests/contracts/test_agent_tool_contracts.py`; `tests/test_field_classifier.py` |
| 2 | CodeQL `actions/unpinned-tag` (medium) | `.github/workflows/ci.yml`; `.github/workflows/pr-pipeline.yml` |
| 2 | semgrep `l9-neo4j-password-assignment` (error) | `.github/workflows/ci.yml`; `tests/integration/test_observed_relationship_producer.py` |
| 1 | Bandit B311 (note) | `odoo_modules/plasticos_research_enrichment/models/perplexity_client.py` |
| 1 | Bandit B112 (note) | `tools/audit_engine.py` |
| 1 | CodeQL `actions/untrusted-checkout/medium` (medium) | `.github/workflows/l9-contract-control.yml` |
| 1 | semgrep `l9-api-key-assignment` (error) | `tests/unit/test_odoo_cross_repo_contract.py` |
| 1 | semgrep `dangerous-subprocess-use-tainted-env-args` (error) | `local_pr_pipeline/run_pr_select_gates.py` |
