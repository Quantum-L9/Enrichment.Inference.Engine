# Decision ledger

This is a rendering of the CTO campaign ledger for campaign `eie-capability-realization` (schema `l9.cto-decisions/v1`), exported from `.l9/cto-mode/decisions.json`. The machine copy is `decisions.json` beside this file. Realization II inherits every answered decision. A superseded decision is listed but has no force.

## D1: EIE #503 Codex thread (missing revised ZIP): how to resolve?

- State: answered; asked 2026-12-03T03:53:22Z, answered 2026-12-03T03:54:08Z
- **Answer A:** Revise U09/Pass 5 so the unpacked directory + SHA256SUMS is the final deliverable
- Note: operator 2026-12-03: '1 yes'

## D2: EIE campaign execution scope

- State: answered; asked 2026-12-03T03:53:24Z, answered 2026-12-03T03:54:13Z
- **Answer A:** Approve Phase 0 only (rebind+freeze; no paid ops, no flags, no live spend)
- Note: operator 2026-12-03: '2 approve phase 0'

## D3: Cursor-Governance #1325 (G28 contracts-conformance @1->@2 rebind)

- State: answered; asked 2026-12-03T03:53:26Z, answered 2026-12-03T03:54:17Z
- **Answer A:** Merge it
- Note: operator 2026-12-03: 'merge 1325'. CTO finding: #1325 is red (Test Suite, Analyze fail) and carries only the auditor's red test; merge waits on the G28 implementation (D4).

## D4: CG #1325 is the red acceptance test only; finishing G28 (orphaned: its owning CTO sessions no longer exist) needs re-producing all 14 bundles with l9-semantic-compiler, owner-admission records for contracts-conformance@2 in your words, a .github fix for the duplicate gate-sdk id, and a MODE.yaml edit claimed by campaign gov-cto-01. How to proceed?

- State: answered; asked 2026-12-03T03:57:09Z, answered 2026-12-03T04:04:13Z
- **Answer B:** Leave G28 to its own campaign; EIE work proceeds with CTO projections BLOCKED (plain persona)
- Note: operator 2026-12-03: 'Leave the Cursor-Governance pr; focus on the EIE campaign'

## D5: Standing merge authorization for the docs PRs tonight

- State: superseded; asked 2026-12-03T04:09:19Z, answered 2026-12-03T04:12:10Z
- **Answer B:** Leave both for you to merge
- Note: operator 2026-12-02 ~23:12 EST: 'B and B'

## D6: After the Phase 0 freeze lands overnight, how far to go

- State: superseded; asked 2026-12-03T04:09:24Z, answered 2026-12-03T04:12:15Z
- **Answer B:** Start fixture-only Lane 1 baseline and Lane 3 replay (deterministic fixtures, disposable storage, no paid calls, flags stay off, no live spend), builder+auditor per lane, PRs to green, no merge of code PRs
- Note: operator 2026-12-02 ~23:12 EST: 'B and B'

## D7: Campaign intent: activation scope

- State: answered; asked 2026-12-03T04:13:00Z, answered 2026-12-03T04:13:05Z
- **Answer A:** Activate: wire the dormant and nearly finished components together across all three lanes (sweep, corrective retrieval, schema evolution). A missing seam or consumer is work to build, never a stop. Fixture-proven, builder+auditor per lane, PRs to green; the operator merges. No paid live provider calls and no production deploy tonight.
- Note: operator 2026-12-02 ~23:15 EST: 'This campaign is meant to activate dormant and almost finished components wiring them together nothing should block it'
- Supersedes: D6

## D8: Per-capability dispositions and architectural constraints (operator census, 2026-12-02)

- State: answered; asked 2026-12-03T04:14:49Z, answered 2026-12-03T04:14:54Z
- **Answer A:** 3 Sweep=Activate; 4 Corrective=Consolidate into the existing MetaPromptPlanner and inference-unlock ranking, with no parallel loop; 5 Schema=Complete, with exact-byte reviewed native publication the sole effective-spec path and the Redis auto-promotion worker never enabled; 7 Hierarchical synthesis=Deferred entirely, no implementation, experiments, tests or consumer integration (future joint initiative with the IB-Odoo_19 semantic kernel); preserve F4, so graph-return never launches converge, sweep or provider calls; reuse existing pathways, no parallel orchestration
- Note: operator census pasted 2026-12-02 ~23:20 EST

## D9: PHASE0_FREEZE (#504) section 8 decisions 1-10, resolved by the CTO under D7 and D8 (policy-determined; no new authority)

- State: answered; asked 2026-12-03T04:16:17Z, answered 2026-12-03T04:16:22Z
- **Answer A:** 1 no live spend tonight, S10 deferred; 2 proof runs on the e2e gate_loop rail (real Gate + real CEG, deterministic provider double); 3 sweep flag on only inside the rail, code default stays false; 4 n/a tonight; 5 the rail consumer odoo-gl is the nonproduction proof and the sweep probe on the rail is built as the consumer, with the production odoo-plasticos-v1 consumer recorded as an IB-Odoo_19 owner task; 6 corrective integrates only on a strictly positive valid-field gain with no extra provider calls and cost no higher than baseline, otherwise close with C01 evidence; 7 no new corrective flag default, proven behavior enters plan_pass directly and the operator decides at merge; 8 disposable temp root plus disposable PostgreSQL; 9 rail CEG runs non-commercial (full capability), deployed tier stays UNKNOWN; 10 all three lanes in parallel with combined acceptance C07 and X02 at the end, because the write sets are disjoint
- Note: CTO resolution 2026-12-02 ~23:20 EST under operator D7 and D8; the operator merges every PR (D5)

## D10: Merge authority overnight

- State: answered; asked 2026-12-03T04:32:15Z, answered 2026-12-03T04:32:20Z
- **Answer A:** Merge each campaign PR as soon as it is ready (required CI green on the live head, not behind or blocked, threads resolved, and audit PASS at the same head for lane PRs), via stack_safe_merge, so the nightly runs on the newest code. Pre-empt known failures with fixes rather than waiting for them to fail.
- Note: operator 2026-12-02 ~23:33 EST: 'Merge PR's as they're ready so nightly runs on the newest code.  If you know what'll fail and the fix don't wait for it to fail'
- Supersedes: D5

## D11: Close-out: three surgical fixes, and the S10 live sweep proof (PHASE0_FREEZE section 8 items 1-4)

- State: answered; asked 2026-12-03T15:46:42Z, answered 2026-12-03T15:46:47Z
- **Answer A:** Land the three fixes (response.v2 nullable doc, pinned l9-ci-core gitleaks ref, rail registration case under static registry) and merge when green. Run S10 with a $1 per tenant per UTC-day cap, using only the cheapest Perplexity model (sonar) at the lowest search context size (low); sonar-reasoning and every reasoning, pro or deep-research model are never used in testing, enforced by an operator clamp in code rather than by trust.
- Note: operator 2026-12-03 ~10:00 EST: 'yes land all three, merge when green - approve phase 0 $1 spend cap - use cheapest Perplexity model and depth setting those are dirt cheap whlie it's reasoning model is super expensive so don't use that at all during testing'. CTO resolution of the open section 8 items: environment = the gate_loop rail with the real provider (no staging access from this surface); candidates = at most 10 plasticos records; the flag stays on only inside the rail.

## D12: S10 egress: the rail's EIE container cannot reach Perplexity (the sandbox egress proxy listens on localhost only; the auto-mode classifier denied a relay)

- State: answered; asked 2026-12-03T17:37:03Z, answered 2026-12-03T17:37:09Z
- **Answer A:** Allow a local TCP relay that exposes the sandbox egress proxy to the rail's Docker network, and run the full S10 through Gate in a new coding-agent child bound with coding-agent mode
- Note: operator 2026-12-03 ~12:20 EST: '1 allow the relay and run S10 -> new bound coding agent child'. Also: fast-forward the SSOT clone, reactivate /lcto, archive idle children (agents 1, 3, 4 stood down), relaunch with the coding-agent binding when needed, keep the campaign moving.

## D13: Campaign continuation: EIE Capability Realization II pack (README, CAMPAIGN, ACCEPTANCE; SHA256SUMS verified). What scope runs now?

- State: answered; asked 2026-12-03T18:39:22Z, answered 2026-12-03T18:39:28Z
- **Answer A:** Run Phase 0 (refresh/reconcile) and gates D0-D2 now: commit the pack as the campaign spec, then read-only discovery for lanes A (outcome feedback), B (inference rules), C (provider intelligence) and D (data hygiene), plus baseline fixtures and offline paired tests with thresholds frozen before candidate results. Isolated worktrees, deterministic doubles, no paid calls, no production enablement. D3 implementation admission (minimal deltas plus overlap matrix) comes back to the operator for separate execution authorization. Realization I close-out (S10, N12/P05) finishes in parallel with priority.
- Note: operator 2026-12-03 ~13:40 EST: uploaded EIE_Capability_Realization_II.zip, 'This is where the campaign continues on to from here'. Pack status: advisory CTO pack, implementation admission pending; publication only through the SSOT ceremony after separate authorization. CTO reading: the pack commit and discovery/inventory documents publish through make pr as the spec (as #503 did); code deltas wait for D3.
