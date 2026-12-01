# EIE CTO end-session brief and handoff — 2026-12-01

**#455 never deploys without L5-GUARD #473; deploy order option A: EIE (#455 + #473) → CEG flags + writer map → Odoo sync shadow then live; CEG guard #639 is merged at 4bbd5bfc.**

- Campaign: LAST-MILE-MATCHING-2026-11-30, repository `Quantum-L9/Enrichment.Inference.Engine` (EIE)
- EIE CTO: `session_013kCcgMPzvCf8kfAwN9P4Ah`; master CTO: `session_013kCcgLQDJ5e32dDYgTPMLB`
- Wind-down ordered by the operator 2026-12-01 23:37Z ("No new assignments. Wind down the swarm ...
  Full among handoffs to git until memory is up which it isn't."). Canonical memory was down: nothing
  in this brief was written to memory; this file is the record.
- Authority for everything below: the campaign pack in this directory's parent
  ([`../START_HERE.md`](../START_HERE.md), [`../DECISIONS.md`](../DECISIONS.md),
  [`../LANES.md`](../LANES.md), [`../lanes/`](../lanes/)). This brief adds only what happened after
  pack update 10 (#472) and the state at stand-down.
- Status at the time of writing: SEE *Final state* (filled in at publication).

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
| A | `session_013kCcgKu7KbnPUHr8QWkAj8` | L5-C #455 (deploy note) | SEE *Final state* | SEE *Final state* |
| B | `session_013kCcgL3tR9TEdq8tqHtjQg` | L-SEMGREP-EIE (#471, #475) | SEE *Final state* | SEE *Final state* |
| C | `session_013kCcgMBGh5QVFUdTdZtPp1` | L10-c2 #459 (merged) | idle | yes (archived earlier) |
| D | `session_013kCcgMV7FJ2dQs5YzTpwie` | L5-GUARD #473 | SEE *Final state* | SEE *Final state* |
| Auditor | `session_013kCcgNtpJFHes6HUaTdLPx` | audits #473, #475; red tests #469, #474 | SEE *Final state* | SEE *Final state* |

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

## Open pull requests

SEE *Final state* for heads, CI and verdicts at publication.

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

## CTO-mode state (verbatim)

`.l9/cto-mode/campaign.json` in the EIE workspace (local, not tracked):

```json
{
  "campaign": "LAST-MILE-MATCHING-2026-11-30",
  "checkin": {
    "cadence_min": 10,
    "last_digest": "sha256:44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a",
    "last_tick_at": "2026-12-01T21:34:22Z"
  },
  "cto_session": "session_013kCcgMPzvCf8kfAwN9P4Ah",
  "grants_permission": false,
  "pool": [
    {"agent": "A", "lane": "SCAN-72", "prs": [], "session": "session_013kCcgKu7KbnPUHr8QWkAj8", "state": "unassigned"},
    {"agent": "B", "lane": "CI-NIGHTLY", "prs": [], "session": "session_013kCcgL3tR9TEdq8tqHtjQg", "state": "unassigned"},
    {"agent": "C", "lane": "L10-c2", "prs": [], "session": "session_013kCcgMBGh5QVFUdTdZtPp1", "state": "unassigned"},
    {"agent": "AUD", "lane": "AUDIT", "prs": [], "session": "session_013kCcgNtpJFHes6HUaTdLPx", "state": "unassigned"}
  ],
  "repos": ["Quantum-L9/Enrichment.Inference.Engine"],
  "schema": "l9.cto-campaign/v1",
  "train": null,
  "updated_at": "2026-12-01T21:34:22Z"
}
```

The file is stale against the pool table above (the tick was last run at 21:34Z; D was launched later).
`.l9/cto-mode/decisions.json`: **absent** in the workspace; decisions live in
[`../DECISIONS.md`](../DECISIONS.md) and the table above.

## Scheduled runs after stand-down

SEE *Final state*.
