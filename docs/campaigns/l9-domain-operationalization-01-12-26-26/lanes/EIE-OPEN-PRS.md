# Lane EIE-OPEN-PRS (campaign L9-DOMAIN-OPERATIONALIZATION-01)

Brief-SHA256: 9ffda99118971c7d6f71d86883c97ef848ce8e73fb0bfb672e5031c28d124bc1

- Repository: Quantum-L9/Enrichment.Inference.Engine. Base: `main` at
  `0aa9a3267d54bbece58341a34be3fbc56538c470` (2026-12-30).
- The digest is computed by the builder over the brief as received (UTF-8, LF,
  final newline).

## Objective

Bring the open work of this repository to ready-to-merge: pull request #634
(PlasticOS cartridge 0.6.6), the dependency updates #658 and #659, and the
changelog text that #665 and #668 left to a later pull request.

## Acceptance criteria

1. #634 is current with `main`, all its checks pass, and its CEG pair matches
   the PlasticOS pack of CEG `main`, or the lane reports exactly which decision
   it waits for.
2. #658 and #659 are current with `main` with every check green, or closed as
   superseded by Dependabot itself.
3. The Unreleased section of `CHANGELOG.md` names #665 and #668 in the words of
   the prepared patch, and the required checks pass on that head.

## Limits

No release, version bump, tag or deployment. Branches are updated by merge,
never by rebase or force. No test is skipped, weakened or deleted. The lane
does not merge.

## How each criterion is met

| Criterion | Where | Work |
|---|---|---|
| 1 | #634 | `main` merged in. CEG's PlasticOS pack moved from 1.9.0 to 1.10.0 after the pair was recorded, so the pinned CEG revision, the vendored pack and the pair proof are refreshed. The cartridge bytes do not change. |
| 2 | #658, #659 | `main` merged in through GitHub's branch update. |
| 3 | This pull request | The prepared text, with `(#668)` added to the entries it describes. |

#665 and #668 left their changelog entries out because any line under
Unreleased conflicts with #634. #634 therefore contains this pull request's
commits, so the two do not conflict while both are open.

## What a merge of #634 releases and deploys

Read on 2026-12-31. A push to `main` deploys nothing. It also releases nothing
as long as it carries no new version, and #634 carries none.

| Question | Evidence |
|---|---|
| Which workflows run on a push to `main`? | `ci`, `codeql`, `compliance`, `docker-build`, `docs-sync`, `gitguardian`, `gitleaks`, `l9-constitution-gate`, `l9-contract-control`, `pr-pipeline` and `supply-chain`. None creates a tag, a release or a deployment, or sends a dispatch. |
| What does `docker-build.yml` publish? | An image in `ghcr.io` with the tags `main`, `latest` and `sha-<commit>`. `readme/CICD_PIPELINE.md` calls it a CI artifact: a deployment uses only the image `l9-release.yml` publishes. |
| What starts a deployment? | `l9-release.yml`, whose only trigger is `workflow_dispatch`. Its first job refuses any ref that is not a `v<MAJOR.MINOR.PATCH>` tag. The latest runs, for v3.1.1 and v3.2.0, were all dispatched on tags. |
| What starts a release? | A schedule outside this repository reads `main` and releases the version in `pyproject.toml` with its dated changelog section (`readme/CICD_PIPELINE.md`, Release). So **a merge that raises the version does lead to a release**. #634 leaves the version at 3.2.0, which was released on 2026-12-26, and writes only under Unreleased. |

The next version bump is therefore the point at which cartridge 0.6.6 enters a
release, and the dispatch of `l9-release.yml` for `production` is the point at
which it is served. The condition for that step stands in `CHANGELOG.md` under
"Before deploying this release" and in the release pull request template.

## Finding F-634-2

Fixed in `cea45edb`: replies agree on a line without its optional numbers, and
each number is then voted on by itself. The test is
`test_a_disputed_bound_costs_the_bound_not_the_line_or_the_tier` in
`tests/contracts/test_plasticos_line_facts_and_computed_tier.py`; the voting
rules are in `tests/unit/test_consensus_optional_numbers.py`.
