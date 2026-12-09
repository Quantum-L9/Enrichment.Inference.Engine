# Lane EIE-STAGED-ARTIFACTS-DOC (campaign EIE-CEG-CONV)

Brief-SHA256: 3f4fd91e9d69379fa85c799fb4396854c48a4976fb3052d24545142b02800384

- CTO: session_013kCcgMyT55Dbib5ccxKP5R (CTO-INTELLIGENCE2); assignment CTO ASSIGN [S-1].
- Builder: a Claude coding-agent session, no PEC (operator decision ECC1).
- Repository: Quantum-L9/Enrichment.Inference.Engine. Base: `main` @ `2238de19aa1d3919148afa26a9f4f752e1ac7d80`.
- The SHA-256 above is the CTO's value. The builder recomputed it from the brief as received (UTF-8, LF, ending in a newline) and got the same value.

## Objective

`CLAUDE.md` said that `STAGED_ARTIFACTS` in `tests/compliance/test_module_reachability.py`
"names three modules". On `main` it names five. Agent guidance that misstates the
list is a correctness defect in the repository's own instructions.

## Write paths

| Path | Change |
|---|---|
| `CLAUDE.md` | The paragraph under "Transport Precision" now points at the list as the single source and drops the hard-coded count and enumeration. |
| `docs/campaigns/EIE-CEG-CONV/lanes/EIE-STAGED-ARTIFACTS-DOC.md` | This spec. |

Non-goals: no change to `tests/compliance/test_module_reachability.py` or to
anything under `app/`. No module is wired or retired.

## Acceptance criteria

1. `CLAUDE.md` no longer states a module count for `STAGED_ARTIFACTS` that
   disagrees with the list on `main`. The brief prefers removing the count and the
   enumeration and pointing at the list; that option was taken, so the paragraph
   cannot drift again.
2. This spec records the exact `STAGED_ARTIFACTS` keys on `main` at the base sha,
   read from the file.
3. The repository's doc checks, its root-file-protection rules and `make test-fast`
   pass locally.
4. Every check on the PR head is green except SonarCloud (l9-ci-core#472).

## `STAGED_ARTIFACTS` at base `2238de19`

Read with `ast` from `tests/compliance/test_module_reachability.py`. The dict is
assigned at line 51 and has 5 keys, in file order:

1. `app.engines.convergence.observation_evidence`
2. `app.engines.inference.nary_inference_engine`
3. `app.services.audit_persistence`
4. `app.engines.graph_sync_client`
5. `app.services.crm.observed_relationship_producer`

For reference, `UNREACHABLE_BASELINE` (line 105) has 2 entries:
`app.engines.convergence.hierarchical_synthesis` and
`app.services.contract_enforcement`.

The builder's finding during EIE-IV-E-INVENTORY-V2 said "four". That was a
partial read of the dict. The CTO's count of five is correct.

## The change

Before (`CLAUDE.md:61-66` at base):

> As of this revision it names three modules: `app.engines.graph_sync_client` (above),
> `app.engines.inference.nary_inference_engine` (…) and `app.services.audit_persistence`
> (…). Edit that list, not this paragraph, when one is wired or retired.

After:

> That list is the single source: read its keys and their reasons there. This file
> deliberately names no count and repeats no entries, because a copy here drifts
> whenever a module is staged, wired or retired. Edit that list, not this paragraph,
> when one changes.

The specific `graph_sync_client` row in the table above that paragraph
(`CLAUDE.md:53`) is unchanged. It describes that module, not the list's size.

## Root-file protection (decision)

- `AGENTS.md:51` lists `CLAUDE.md` as a T4 governance document, which requires
  "PR + 2 reviewers" (`AGENTS.md:30`). This lane changes it only through a PR,
  which receives an exact-head independent audit, and the CTO merges only on a
  directive.
- `AGENTS.md` declares itself append-only (`AGENTS.md:360`). `CLAUDE.md` carries
  no append-only marker or required commit line, and earlier PRs edited this same
  paragraph in place (#247 `dfa815d`; history of the file: #231, #259, #317, #337).
  An in-place edit is therefore the repository's established path. No rule
  forbids this change, so no CTO-QUESTION was needed.
- No test, tool or workflow parses this paragraph. `git grep` for `CLAUDE.md`
  under `tests/`, `tools/`, `scripts/` and `.github/` finds only path mentions and
  a size budget in `tools/ai_review.py:41`.

## Known stale copy, outside this lane

`docs/evidence/iv-e-import-inventory.md:96` quotes the old line (`CLAUDE.md:62`,
"names three modules"). That document is evidence pinned to `main` @ `8f0627e9`
and says so in its header, so it is a dated snapshot, not live guidance. It is
also outside this lane's write paths, so it is left unchanged.

## Verification (this session)

| Command | Result |
|---|---|
| `ast` read of `STAGED_ARTIFACTS` in `tests/compliance/test_module_reachability.py` at `2238de19` | 5 keys (listed above) |
| `make test-fast` (repo `.venv` from `tools/deps/install_locked.sh full`, Python 3.12) | `7000 passed, 3 skipped, 18 warnings in 228.57s`; `PR-fast: tests=7003 passed=7000 skipped=3`; exit 0. This selection includes `tests/compliance/test_module_reachability.py`. |
| `docs-consistency.yml` steps run locally: `AGENTS.md` has an Autonomy Tiers section; INV-1 through INV-20 are present in `docs/INVARIANTS.md`; `make agent-check` appears in 4 `*.md` files (limit 15) | all pass |
| `docs-sync.yml` "Check Markdown Links" | neither changed file contains a relative markdown link, so the step has nothing to resolve in this diff |
| `grep -n "names three modules" CLAUDE.md` | no match |
| `git diff --stat origin/main -- app tests` | empty |
