# EIE CTO end-session brief and handoff — 2026-12-01

**#455 never deploys without L5-GUARD #473; deploy order option A: EIE (#455 + #473) → CEG flags + writer map → Odoo sync shadow then live; CEG guard #639 is merged at 4bbd5bfc.**

## M16 is half delivered (operator-accepted, 2026-12-01)

- **Decision M16 = BOTH guards.** CEG's half is merged: `Cognitive.Engine.Graphs#639` at CEG `main`
  `4bbd5bfccdae` (flag `sync_unlive_contract_refusal_enabled`, default ON). With
  `SYNC_PROVENANCE_PRECEDENCE_ENABLED` off, CEG refuses any batch carrying an enriched-marked row, whole and
  before any write, with `TwoWriterContractNotLiveError`.
- **EIE's half is not merged.** L5-GUARD #473 (and the auditor's tests #474 into its branch) stopped at a
  clean stop this session; its exact head, CI, open review threads, the `test_production_wiring`
  classification so far and "full re-audit NOT done" are under *Final state*.
- **The operator accepted this** on 2026-12-01 (relayed by the master: "I accept the Consequence: the
  two-writer guard does not land on EIE tonight ... M16 is only half delivered").
- **In practice:** until #473 merges, EIE has no client-side guard. Protection against a premature
  shared-field write rests on CEG's refusal alone, and unmarked pre-#455 EIE rows on a flags-off CEG are
  still last-write-wins. #455 must not merge or deploy before #473. Deploy order option A is unchanged.
- **First next actions, in order:**
  1. Merge Cursor-Governance #1337, so the merge tool can merge EIE at all (today it refuses every EIE
     merge: EIE answers its branch-protection probe with a 404 "Branch protection has been disabled on this
     repository.").
  2. Merge #471 (ready at `9faec330d949c4a63c8a054095c8dd308957d7a0`) with `stack_safe_merge.py`.
  3. Finish #473: classify the intermittent `test_production_wiring` failure, resolve its review threads,
     full re-audit at the final head, merge together with #474.
  4. Build L10-c4 (echo guard and companion resync; red tests #469, retargeted onto its lane branch). M-L10C4
     requires it before #455's final proof.
  5. Only then #455 (its final proof first).
  6. Gate's four-cell acceptance run (lane 4n, order A) on the master's GATE.

## Session record

- Campaign: LAST-MILE-MATCHING-2026-11-30, repository `Quantum-L9/Enrichment.Inference.Engine` (EIE)
- EIE CTO: `session_013kCcgMPzvCf8kfAwN9P4Ah`; master CTO: `session_013kCcgLQDJ5e32dDYgTPMLB`
- Wind-down ordered by the operator 2026-12-01 23:37Z ("No new assignments. Wind down the swarm ...
  Full among handoffs to git until memory is up which it isn't."). Canonical memory was down: nothing
  in this brief was written to memory; this file is the record.
- Authority for everything below: the campaign pack in this directory's parent
  ([`../START_HERE.md`](../START_HERE.md), [`../DECISIONS.md`](../DECISIONS.md),
  [`../LANES.md`](../LANES.md), [`../lanes/`](../lanes/)). This brief adds only what happened after
  pack update 10 (#472) and the state at stand-down.
- Final state at halt: see *Final state* below.

## Session goal

Resume the EIE side of the last-mile campaign: land the CEG two-writer contract work (L5-C #455,
L10-b #454, L10-c2/c3 confidence companions), contain the two-writer hazard (M16, L5-GUARD), and
clear EIE's blocking Semgrep set (L-SEMGREP-EIE), under the 4 coders + 1 auditor cap.

## What landed on `main` this session (merge commits)

| PR | Lane | Merge | Audit |
|---|---|---|---|
| #460 | PACK-7 | `7e2e003` | exempt (docs) |
| #461 | CI-NIGHTLY | `b92253d` | PASS @ `4526126` |
| #463 | SCAN-72 | `91a6e8b` | PASS @ `82581e3` |
| #465 | PACK-8 | `b784280` | exempt (docs) |
| #459 | L10-c2 (v1 X_confidence) | `3de2e58` | PASS @ `bea62d8` |
| #454 | L10-b (extension keys, rows only) | `2d91395` | PASS after F1–F3 |
| #468 | PACK-9 (L10-c4 spec) | `b74e799` | exempt (docs) |
| #466 (+ #467 into lane) | L10-c3 (v2 X_confidence = consensus score) | `5f0ab29` | PASS @ `d3b1baf`; head moved only by #467 |
| #472 | PACK-10 (L5-GUARD, L-SEMGREP-EIE specs, M16, M-CYCLE) | `717a1a0` | exempt (docs) |

What did not land: see *Open pull requests* and *Lanes not started or stopped*.

## Pool record

| Slot | Session | Last lane | Final state | Archived |
|---|---|---|---|---|
| A | `session_013kCcgKu7KbnPUHr8QWkAj8` | L5-C #455 (deploy note) | stood-down | yes |
| B | `session_013kCcgL3tR9TEdq8tqHtjQg` | L-SEMGREP-EIE (#471, #475) | stood-down | yes |
| C | `session_013kCcgMBGh5QVFUdTdZtPp1` | L10-c2 #459 (merged) | idle | yes (archived earlier) |
| D | `session_013kCcgMV7FJ2dQs5YzTpwie` | L5-GUARD #473 | stood-down | yes |
| Auditor | `session_013kCcgNtpJFHes6HUaTdLPx` | audits #473, #475; red tests #469, #474 | stood-down | yes |

## Decisions after pack update 10 (newest last)

All earlier decisions are in [`../DECISIONS.md`](../DECISIONS.md) (through M-SEMGREP).

| Id | Question | Answer | Who | When (2026-12-01) |
|---|---|---|---|---|
| M-L5GUARD-REVIEW | CodeRabbit on #472: stale answers and re-probe | Send-time demotion epoch (a promoting answer applies only if no demotion since its request was sent); unproven tenants with deferred intents are re-probed at start and on the dispatch cycle (2 s → 300 s), replay on live | EIE CTO; accepted as acceptance items by the master | ~21:50Z / 22:00Z |
| M-LINEPROV | Which lane makes EIE rows carry line_provenance / X_provenance | #455 alone (PlasticOS 0.6.3 full mode). Main ships 0.6.2 legacy, so a two-writer CEG refuses EIE rows whole (`line_provenance_absent`), once, terminal (`packet_router.py:760-761`, `side_effect_coordinator.py:559-568`, `pg_store.py:1453-1455`); no re-drive exists | EIE CTO, from code | ~22:07Z |
| M-ORDER-A | Deploy order | Option A recommended: EIE (#455 + L5-GUARD #473) → CEG flags + writer map → Odoo sync (shadow then live). Option B (CEG flags first) is safe but every legacy EIE row in the gap is refused once and never re-driven; re-converge affected entities. With both M16 guards merged every order is safe for Odoo's data; orders differ only in lost enrichment. CEG's checklist (#639) states the same | master | 22:07Z |
| M-CYCLE-2 | Is "behind main" blocking? | No: EIE has no up-to-date rule; a ready line needs CI green at the live head and GitHub `clean` or `unstable`. Catch up only on `behind`/`blocked` | master | 22:44Z |
| M-32TESTS | L5-GUARD changes 32 existing test expectations | Accepted in principle (probe-first deferral is designed): PR-body table of before/after + rule per assertion; auditor confirms each; any test whose send-path intent is no longer exercised gets a sibling proving it with the contract live | master | 22:44Z |
| M-ACK-ROBUST | Malformed probe ack raised TypeError | Fix as not live; acceptance: any malformed, unexpected-type or partial ack reads as not live and never raises out of the guard | master | 22:44Z |
| M-SEAM-ACCESS | Auditor needs Gate harness and CEG flag names for L5-GUARD seam tests | Granted read-only add_repo for Constellation.Gate and CEG | EIE CTO | 22:46Z |
| M-475-NARROW | #475: run-time sha256 of test keys trips CodeQL `py/weak-sensitive-data-hashing` (high) | Option (a): marker fix only; the 3 hardcoded-credential findings stay open — the honest fix needs an app-side helper in chassis-owned `app/core/auth.py` (SCAN-AUTH, held) | EIE CTO | 23:45Z |
| M-WINDDOWN | Operator wind-down | No new lanes or agents; each in-flight lane ends ready (a) or clean-stopped (b); handoff to git | operator via master | 23:37Z |

## Lanes not started or stopped

| Lane | Spec | State | Exact next action |
|---|---|---|---|
| L10-c4 (echo guard companion resync) | [`../lanes/L10-c4-echo-guard-companion-resync.md`](../lanes/L10-c4-echo-guard-companion-resync.md) | Red unit tests only (#469 @ `4155485b`, targets main, red by design); no implementation | After L5-GUARD merges: launch a builder off main; retarget #469 base to its lane branch (never merge #469 red into main); seam tests per the spec (Gate harness, two-writer) |
| L10-b2 (extension completeness) | [`../lanes/L10-b2-extension-completeness.md`](../lanes/L10-b2-extension-completeness.md) | Not started | After L10-c4 (shares `pg_store.py`; also `handlers.py`, `packet_router.py` with L5-GUARD). Mandatory before L10 is reported done (M-L10B-SCOPE) |
| L5-C-F1 (echo admission) | [`../lanes/L5-C-F1-echo-admission.md`](../lanes/L5-C-F1-echo-admission.md) | Not started | After #455 merges |
| L-SEMGREP-EIE, 7 refused rows | [`../lanes/L-SEMGREP-EIE.md`](../lanes/L-SEMGREP-EIE.md) | Blocking; l9-ci-core refused narrowing for `gate_loop_driver.py:180` (×2), `rail.py:1701/1717/1729`, `test_gate_registration.py:73/141` | Per-row proposal of an honest code fix (no renames, no nosemgrep); rows with no honest fix stay blocking and are reported |
| L-SEMGREP-EIE, 3 digest rows | same | Open (M-475-NARROW) | Needs an app-side digest helper in `app/core/auth.py`: a SCAN-AUTH decision for the operator |
| L-SEMGREP-EIE, 13 narrowable rows | same | Done in the rule: l9-ci-sdk#153 merged at SDK `main` `e9407b71`; l9-ci-core's read-only re-scan at EIE `717a1a08` (Core `af950848`, semgrep 1.186.0, no baseline or waivers) went 24 → 11 blocking: the 4 TRUE rows plus the 7 refused rows | EIE's nightly scan sees it only after Core's SDK pin advances to `e9407b71` (first next action in the Core handoff) |
| Held without dispatch (M-RESUME) | — | INFRA, GATE-KEY-IDS, Q-L10-4, F17-FOLLOW, OPENAPI-EXTRA `extra=forbid`, L10-f/g/h/NAMING, CEG-REVIEWED-RECEIPT, Q-L10-3-CONFIRM, SCAN-AUTH | Operator decision each |

## Pending operator items

1. Deploy: follow option A (M-ORDER-A); #455 never deploys without #473.
2. SCAN-AUTH: whether `app/core/auth.py` may gain a digest helper (unblocks the 3 digest rows).
3. A re-drive tool for `failed_terminal` graph-sync intents: none exists; the master raises it only if asked.

## Open findings and hazards

- **Two-writer cell refuses EIE rows until #455** (expected): Gate's docker two-writer run on EIE
  `5f0ab29` refused `E2E-EIE-EGRESS-1` with `line_provenance_absent`; default configuration 24/24.
  Gate will run the two-writer cell as #455's acceptance proof (lane 4n, order A, after #455 and #473 merge).
- **Merge tool**: refused every EIE merge (EIE answers branch-protection 404 with "Branch protection has
  been disabled on this repository."); Cursor-Governance lane EIE-CLASSIC owns the fix. #471 waited on it.
- **test_validators.py hazard**: do not run `environment/agents/tools/test_validators.py` in any
  Cursor-Governance tree that does not contain `34ba5ce3` (it deletes `$TMPDIR`).
- **N-1**: five cross-engine pair tests fail on EIE `main` against CEG ≥ #612 until #455 merges
  (M-N1-RED); identical on `main`, not a regression.
- **Codex review**: the repository's Codex review hits its usage limit; CodeRabbit is the active bot reviewer
  (it skips PRs whose base is not `main`).

## Cross-repo state referenced

- CEG `main` `4bbd5bfc`: guard #639 merged (`sync_unlive_contract_refusal_enabled` default ON;
  failure payload `error == "TwoWriterContractNotLiveError"`, frozen); probe witnesses #637 (`cbe1f95c`,
  `tests/integration/test_plasticos_flag_matrix_witness.py`); line-takeover witnesses #635; confidence-stale
  #629; enrich guard #634.
- Gate lanes 4L (converge v2 seam) and 4n (order-A acceptance) depend on EIE heads in this brief.

## Final state (at halt, 2026-12-01 ~23:58Z)

Operator, 23:59Z: "Halt all lanes except Cursor-Governance right now." Every agent reported
`stood-down` and "no unpushed work". The EIE merge tool refuses every merge until Cursor-Governance
#1337 lands, so nothing below can merge before then.

### Open pull requests

| PR | Lane | Head (40) | Base | GitHub | CI at head | Audit verdict (audited head) | Threads | Order / next step | Owner |
|---|---|---|---|---|---|---|---|---|---|
| #471 | L-SEMGREP-EIE PR 2 (TestClient receivers) | `9faec330d949c4a63c8a054095c8dd308957d7a0` | main | clean | 50 success, 0 failure (one superseded `pr / body` cancelled) | PASS (`6ba3f6f42a68f6ec20c43fc3d6f818c046503c6d`; live head is a pure merge of it with main `717a1a08`) | 0 | **READY.** Merge first after #1337, with `stack_safe_merge.py` | B (stood down) |
| #473 | L5-GUARD (EIE half of M16) | `8ee0a828ea70423b9a18202bf1b23cc18c88a034` | main | blocked | running at halt (42 success, 10 in progress, 0 failure) | FAIL at `1ff43d18f3362a0de68ce6212047a873bffb0ad5`: a deferred version does not hold back a newer version of the same entity, and the released one is then superseded (red tests in #474); lane lacked #474's seam-test commit `3a29a3b7`. **Full re-audit NOT done.** Earlier FAIL at `c7debdf7` (findings 1–4) remediated by D | 0 (last bot thread, "unused global pytestmark", answered as a false positive and resolved) | Merge #474 into the lane, fix the deferred-version supersession, full re-audit at the final head, then ready line; merges before #455 | D (stood down) |
| #474 | Auditor red tests for #473 | `c20cb32ec9ce4dbf2defc89418bbf8304939e325` | `l5/guard-two-writer-live` | clean | 25 success | auditor-authored | 0 | Merge into #473's branch (never into main red) | Auditor (stood down) |
| #475 | L-SEMGREP-EIE PR 1 (credential findings) | `f3b35fea563e6ec80528fe862fc01594e63cc977` | main | blocked | **gitleaks FAILS** (3 hits from the commit restoring the precomputed digests) | FAIL at this head: gitleaks; PR body does not state the 3 digest findings as open. **Audit NOT done** beyond that | 0 | Decide the 3 digest rows (SCAN-AUTH: an app-side digest helper in `app/core/auth.py`); until then keep only the marker fix and do not restore literal digests that gitleaks flags | B (stood down) |
| #455 | L5-C, PlasticOS 0.6.3 full mode | `e20ee0e8fc9f3f352d0d37769194cd4f09fc5fd1` | main | clean | 51 success | PASS at `b69a81f`, restated at `704da4e`; later heads (main merges, deploy note, thread fix) not re-audited | 0 | **Must not merge or deploy before #473.** Then final proof (suite + N-1 vs current CEG) and re-audit of the delta. Deploy note (CHANGELOG L5-C entry and A's pinned PR comment 7325678942) carries order A and #473's bounds. Open question from A: does L5-C-F1 become a deploy prerequisite? (unanswered) | A (stood down) |
| #469 | Auditor red tests for L10-c4 | `4155485b7786a49234610dab42b9f894592e0805` | main | blocked | red by design (4 intended failures) | auditor-authored | 0 | Retarget onto the L10-c4 lane branch when a builder opens it; never merge red into main | Auditor (stood down) |

### Pool at halt

| Agent | Session | Last lane | State | Archived |
|---|---|---|---|---|
| A | `session_013kCcgKu7KbnPUHr8QWkAj8` | L5-C #455 | stood-down, no unpushed work | yes, by the EIE CTO at halt |
| B | `session_013kCcgL3tR9TEdq8tqHtjQg` | L-SEMGREP-EIE #471, #475 | stood-down, no unpushed work | yes, by the EIE CTO at halt |
| C | `session_013kCcgMBGh5QVFUdTdZtPp1` | L10-c2 #459 (merged) | idle | yes (earlier) |
| D | `session_013kCcgMV7FJ2dQs5YzTpwie` | L5-GUARD #473 | stood-down, no unpushed work | yes, by the EIE CTO at halt |
| Auditor | `session_013kCcgNtpJFHes6HUaTdLPx` | #469, #474; audits of #473, #475 | stood-down, no unpushed work | yes, by the EIE CTO at halt |

### Scheduled runs after stand-down

None of this CTO's scheduled check-ins remain pending after the halt (one-shot reminders, all fired).
Other CTOs' check-ins are theirs.

### Ledger mirror

`cto_campaign.py decide` wrote the ledger locally; its registry mirror failed ("campaign
LAST-MILE-MATCHING-2026-11-30 has no claim on Quantum-L9/Enrichment.Inference.Engine; register a lane
first"). Next session: register a lane, then `cto_campaign.py decide push`.

## CTO-mode state (verbatim, final)

`.l9/cto-mode/campaign.json` (EIE workspace, local, not tracked):

```json
{
  "campaign": "LAST-MILE-MATCHING-2026-11-30",
  "checkin": {
    "cadence_min": 10,
    "last_digest": "sha256:59e83afe3bc054d9a435a8ae210f97f88774654adfb78b1a2c4148094349c698",
    "last_tick_at": "2026-12-01T23:57:07Z"
  },
  "cto_session": "session_013kCcgMPzvCf8kfAwN9P4Ah",
  "grants_permission": false,
  "pool": [
    {
      "agent": "A",
      "lane": "L5-C",
      "prs": [
        455
      ],
      "session": "session_013kCcgKu7KbnPUHr8QWkAj8",
      "state": "stood-down"
    },
    {
      "agent": "B",
      "lane": "L-SEMGREP-EIE",
      "prs": [
        471,
        475
      ],
      "session": "session_013kCcgL3tR9TEdq8tqHtjQg",
      "state": "stood-down"
    },
    {
      "agent": "C",
      "lane": "L10-c2",
      "prs": [
        459
      ],
      "session": "session_013kCcgMBGh5QVFUdTdZtPp1",
      "state": "stood-down"
    },
    {
      "agent": "AUD",
      "lane": "AUDIT",
      "prs": [
        469,
        474
      ],
      "session": "session_013kCcgNtpJFHes6HUaTdLPx",
      "state": "stood-down"
    },
    {
      "agent": "D",
      "lane": "L5-GUARD",
      "prs": [
        473
      ],
      "session": "session_013kCcgMV7FJ2dQs5YzTpwie",
      "state": "stood-down"
    }
  ],
  "repos": [
    "Quantum-L9/Enrichment.Inference.Engine"
  ],
  "schema": "l9.cto-campaign/v1",
  "train": null,
  "updated_at": "2026-12-01T23:58:14Z"
}
```

`.l9/cto-mode/decisions.json` (the tool ledger; the full decision record is
[`../DECISIONS.md`](../DECISIONS.md) and the table above):

```json
{
  "decisions": [
    {
      "answer": "A",
      "answered_at": "2026-12-01T23:57:12Z",
      "asked_at": "2026-12-01T23:56:24Z",
      "id": "M16",
      "note": "operator 2026-12-01 ~21:19Z: yes BOTH, CEG flag on by default; operator 23:58Z accepted M16 half delivered (CEG #639 merged at 4bbd5bfc, EIE #473 not merged)",
      "options": [
        {
          "key": "A",
          "text": "both guards"
        },
        {
          "key": "B",
          "text": "EIE guard only"
        },
        {
          "key": "C",
          "text": "CEG refusal only"
        },
        {
          "key": "D",
          "text": "deploy ordering only"
        }
      ],
      "question": "L5-GUARD: guard EIE and/or CEG against shared-field writes to a CEG whose two-writer contract is not live?",
      "recommended": "A",
      "state": "answered",
      "supersedes": null
    },
    {
      "answer": "A",
      "answered_at": "2026-12-01T23:57:12Z",
      "asked_at": "2026-12-01T23:56:25Z",
      "id": "M-ORDER-A",
      "note": "master 2026-12-01 22:07Z; operator executes deploys and may choose B at its stated cost",
      "options": [
        {
          "key": "A",
          "text": "EIE (#455+#473) then CEG flags + writer map then Odoo sync shadow then live"
        },
        {
          "key": "B",
          "text": "CEG flags first (legacy EIE rows refused once, never re-driven)"
        }
      ],
      "question": "Deploy order for #455",
      "recommended": "A",
      "state": "answered",
      "supersedes": null
    },
    {
      "answer": "A",
      "answered_at": "2026-12-01T23:57:13Z",
      "asked_at": "2026-12-01T23:56:25Z",
      "id": "M-WINDDOWN",
      "note": "operator 23:37Z wind-down; 23:53Z and 23:59Z halt all EIE lanes",
      "options": [
        {
          "key": "A",
          "text": "wind down and hand off to git"
        },
        {
          "key": "B",
          "text": "continue"
        }
      ],
      "question": "Continue or wind down the EIE swarm?",
      "recommended": null,
      "state": "answered",
      "supersedes": null
    }
  ],
  "grants_permission": false,
  "schema": "l9.cto-decisions/v1"
}
```
