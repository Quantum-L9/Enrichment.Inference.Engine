# Lane SCAN-WF — workflow alerts and the two non-test errors

- Implements: SCAN-55 ([`../DECISIONS.md`](../DECISIONS.md)); release-blocking
  under REL-SCAN-BLOCK
- Status: GO on a free slot, spec first; runs after PG-IN-CI (#483), which
  also edits `.github/workflows/ci.yml`
- Merge method: squash, off `main`, not stacked

## Objective

Close the 11 non-test code-scanning findings outside `app/` by changing the
code that raises them.

## Source

Core's nightly central scan, issue #379 (night 2026-12-01, commit
`3e5022941af3`). The live code-scanning API refuses this campaign (403), so
the list is copied from the issue body, which names every alert by number,
rule and path.

## Scope: 11 alerts

| Alert | Rule | Severity | Path |
|---|---|---|---|
| #6, #7, #1754 | `actions/missing-workflow-permissions` | medium | `.github/workflows/l9-contract-control.yml` |
| #9, #10, #1753 | `actions/missing-workflow-permissions` | medium | `.github/workflows/l9-constitution-gate.yml` |
| #1755 | `actions/untrusted-checkout/medium` | medium | `.github/workflows/l9-contract-control.yml` |
| #1756 | `actions/unpinned-tag` | medium | `.github/workflows/ci.yml` |
| #1757 | `actions/unpinned-tag` | medium | `.github/workflows/pr-pipeline.yml` |
| #1264 | semgrep `dangerous-subprocess-use-tainted-env-args` | error | `local_pr_pipeline/run_pr_select_gates.py:107` |
| #1772 | `l9-neo4j-password-assignment` | error | `.github/workflows/ci.yml` (the CI neo4j service password) |

## Rules

- Code fixes only: no dismissals, allowlists, `nosemgrep`, path excludes or
  baseline changes.
- A change to a required check's name, or to any workflow's write scope, is
  named in the PR body.
- If the neo4j service password has no honest fix, it stays open and is
  reported with the reason.

## Exclusive paths

- `.github/workflows/l9-contract-control.yml`
- `.github/workflows/l9-constitution-gate.yml`
- `.github/workflows/ci.yml` (only the lines the alerts name)
- `.github/workflows/pr-pipeline.yml` (only the line the alert names)
- `local_pr_pipeline/run_pr_select_gates.py`
- tests that pin these files' behaviour, named in the PR

## Dependencies

- After PG-IN-CI (#483) merges (shared `ci.yml`).

## Acceptance

- Each of the 11 alerts is fixed in code, or (neo4j password only) stated as
  open with the reason.
- Workflow write scopes and required check names unchanged, or every change
  named in the PR body.
- CI green; independent audit PASS at the final head.
