# LAST-MILE-MATCHING-2026-11-30 — EIE campaign pack

This directory is the campaign pack for the Enrichment.Inference.Engine (EIE)
side of campaign LAST-MILE-MATCHING-2026-11-30. Auditors and the master CTO
validate EIE's lanes against it. Nothing a decision or a proof depends on lives
only in a session transcript or scratch file. It lives here.

- Repository: `Quantum-L9/Enrichment.Inference.Engine`
- EIE CTO session: `session_013kCcgMPzvCf8kfAwN9P4Ah` (resumed 2026-12-01 ~16:20Z;
  the earlier CTO `session_017xwbxxkx1LzX997zwHp12i`, its pool and its auditor
  no longer exist; session ids in older rows are history)
- Master CTO session: `session_013kCcgLQDJ5e32dDYgTPMLB` (earlier
  `session_017xwbxvaCHZNqUUPmnzzuNf`)
- Pool (operator, 2026-12-01): at most four coding agents and one auditor;
  members are listed in [`LANES.md`](LANES.md) *Pool*
- Cross-repository contracts and operator decisions: the master ledger in
  Cursor-Governance,
  [`docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md).
  This pack cites it by id and does not fork it.
- Plan of record: `cryptoxdog/IB-Odoo_19` PR #683,
  `docs/campaigns/last-mile-11-30-26/README.md` (slice L5 "two writers, one
  line set").

## Read in this order

| File | What it holds |
|---|---|
| [`CONTRACT.md`](CONTRACT.md) | Objective, non-goals, constraints, done-criteria for EIE |
| [`DECISIONS.md`](DECISIONS.md) | Every operator and master decision EIE acts on, by id, with source |
| [`LANES.md`](LANES.md) | Lane matrix: lane, spec, PR, full head, proof, auditor verdict, status |
| [`lanes/`](lanes/) | One spec per lane: objective, scope, exclusive paths, acceptance tests, dependencies, merge method |
| [`designs/`](designs/) | Designs and findings that are not lanes yet, and answers given to other CTOs |
| [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) | Questions still waiting on an owner |
| [`EVIDENCE.md`](EVIDENCE.md) | CI runs, combined-revision proofs, merge commits |

## Rules this pack follows

1. No lane is dispatched unless its spec file is in this pack on a pushed
   branch.
2. A `CTO-STATUS: ready-to-merge` line names the lane spec path.
3. Anything held only in a scratchpad, working file or transcript that a
   decision or proof depends on is moved here.
4. The pack is kept current by follow-up docs PRs; it is never code.
