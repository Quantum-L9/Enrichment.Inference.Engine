# CEG and EIE code fixes

CEG (nightly findings issue #642, run-failure issue #879):

- `accept-eie-ceg.yml` and `accept-gate-seam.yml` report no actionlint `expression` error (code-scanning alerts #1355, #1356).
- Those two workflows no longer check out and run code chosen by an untrusted ref, so alerts #1370 and #1371 (`actions/untrusted-checkout/medium`) have no cause left, and each workflow still does its acceptance job.
- `ci-quality.yml` and `nightly.yml` pin every third-party action to a full commit SHA (alerts #1093, #1197).

EIE (nightly findings issue #379, run-failure issue #638):

- `accept-gate-seam.yml`, `accept-eie-ceg.yml` and `l9-contract-control.yml` no longer check out and run code chosen by an untrusted ref (alerts #2069 to #2074, #1755), and each workflow still does its job.
- `app/services/domain_spec_workflow.py` creates files with no more access than their readers need (alert #1768), proved by a test that fails before the fix. The same alert in `tests/unit/test_native_descriptor_cleanup.py` and `tests/integration/test_native_domain_publication.py` (#1769 to #1771) is fixed without weakening what those tests assert.
- The two URL substring checks in `tests/test_field_classifier.py` and `tests/contracts/test_agent_tool_contracts.py` (#3, #4) compare the parsed host.
- The value behind alert #1788 in `tests/unit/test_score_api_compare_explain.py` is shown to be a made-up fixture and is built so the scanner does not read it as a key. If it could be a real credential, stop and report its kind and location, never its value.
- The readiness endpoint that the deploy probe reads returns the running version, so l9-deploy can compare it with the release. Read `.l9/deployment.yaml` for the path, and declare the field there only if the contract schema has one.

Both:

- A finding that turns out to be wrong or harmless is reported with evidence and left alone. Dismiss no alert, add no waiver, skip no test, weaken no check.
