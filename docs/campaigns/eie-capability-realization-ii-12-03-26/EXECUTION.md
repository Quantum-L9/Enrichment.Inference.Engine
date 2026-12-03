# Realization II: executable campaign plan

This file is the CTO's executable form of the pack in this directory.

The pack defines intent, lanes and tests:
- [README.md](README.md), [CAMPAIGN.md](CAMPAIGN.md) and [ACCEPTANCE.md](ACCEPTANCE.md);
- verify them with `sha256sum -c SHA256SUMS`.

This file binds the pack to owners, branches, gates, commands and the decision ledger, so that any CTO can run or adopt it. It grants no permission beyond the decisions in [DECISIONS.md](DECISIONS.md).

| Field | Value |
|---|---|
| Campaign id | `eie-capability-realization`, phase **Realization II** (continues Realization I, `docs/campaigns/eie-capability-realization-12-02-26/`) |
| CTO session | `session_01FYrDGXxmuAZbwsn2XV6M1m` |
| CTO mode | ACTIVE, with the eight projections bound (re-bound 2026-12-03 17:37Z) |
| Repository | `Quantum-L9/Enrichment.Inference.Engine` (push) |
| Read-only peers | `Quantum-L9/cognitive.engine.graphs`, `Quantum-L9/constellation.gate`, `Quantum-L9/Gate_SDK` |
| Baseline | EIE `main` at `1a639d1` when this plan was written (the pack reviewed `8cd64131`). Each lane records its own fetched baseline SHA. |
| Authority | Operator decision D13 (Phase 0 and D0-D2 now; D3 and later need separate authorization) |

## 1. Gates

Each gate lists its exit criteria and whether it needs the operator.

| Gate | Exit criteria | Operator authorization |
|---|---|---|
| **D0** Refresh | `PHASE0_REFRESH.md`: main SHA and tree; open PR heads, bases and merge bases; Realization I deltas since `8cd64131` (#522, #523, #524, in-flight N12/S10); the governing projection bundle revision; applicable `docs/contracts/**`; an observed/inferred/unknown table | none (D13) |
| **D1** Inventories | Four lane inventories (A-D). Every candidate has an eight-stage trace: intent, implementation, caller, config, contract, persistence, consumer, measurable outcome. Every symbol and test is listed, including indirect callers and operator roots. Every historical finding is marked current, fixed or stale | none (D13) |
| **D2** Paired-test specs | For each candidate, fixtures, oracle, baseline SHA, provider scripts, budgets and metrics are **frozen before any candidate result**. A01-D06 are written as executable specifications | none (D13) |
| **D3** Admission | The CTO reviews the smallest sufficient delta per candidate, the combined overlap matrix (`OVERLAP.md` + `lanes/BC_OVERLAP.md`) and external-owner blockers, then asks the operator, through `cto_campaign.py decide ask`, which deltas to admit | **required** |
| **D4** Implement | Only admitted deltas, each with its negative witnesses, as builder + auditor lanes | covered by D3 |
| **D5** Combined proof | `cto_integrate.py build/run --purpose campaign_close/check` on the combined head; X01-X05 regression receipts; independent review | none |
| **D6** Close | Each candidate is classified as activate, complete, consolidate, relocate, retire, defer or blocked. A no-benefit candidate needs no code change. The closure ledger carries revision-bound evidence and residuals | none (D10 merges) |

Standing limits apply at every gate:
- **Spend:** no paid provider call without explicit approval (D11). Two separate controls apply:
  - `app/core/sonar_clamp.py` (#522) pins the model to `sonar` and the search context to `low`. It enforces no dollar limit.
  - The $1 cap is the sweep's daily budget ceiling, `L9_SWEEP_MAX_DAILY_BUDGET_USD=1` together with the request's `daily_budget_usd`, enforced through the sweep budget ledger (`app/engines/enrichment_sweep.py`). It applies to sweep spend only.

  Neither control is a vendor billing ceiling.
- **Deployment:** no production enablement.
- **Out of scope:** no hierarchical synthesis, n-ary inference, CRM adapters, observed relationships, scoring relocation or autonomous agents (D8, CAMPAIGN.md).

## 2. Lanes

Phase 0 and D0-D2 are read-only discovery. Comparative tests are specified at D2 and implemented only after D3.

| Lane | Scope (pack section) | Branch | Write paths (under this directory) | Agent | Brief |
|---|---|---|---|---|---|
| **PACK** | This pack, the plan, the ledger and the agent roster ([ROSTER.md](ROSTER.md)) | `cto/eie-r2-campaign-pack` | README.md, CAMPAIGN.md, ACCEPTANCE.md, SHA256SUMS, EXECUTION.md, DECISIONS.md, decisions.json, ROSTER.md, briefs/**, PACK_SHA256SUMS | CTO | this file |
| **R2-AD** | Phase 0 refresh, plus Lane A (outcome feedback) and Lane D (data hygiene) | `agent/eie/r2-ad-discovery` | PHASE0_REFRESH.md, OVERLAP.md, lanes/A_OUTCOME_FEEDBACK.md, lanes/D_DATA_HYGIENE.md | `eie-R2-ad` | [briefs/R2-AD.md](briefs/R2-AD.md) |
| **R2-BC** | Lane B (inference-rule consolidation) and Lane C (provider intelligence) | `agent/eie/r2-bc-discovery` | lanes/B_INFERENCE_RULES.md, lanes/C_PROVIDER_INTELLIGENCE.md, lanes/BC_OVERLAP.md | `eie-R2-bc` | [briefs/R2-BC.md](briefs/R2-BC.md) |
| **Audit** | Independent completeness audit of each discovery PR against the code | none; findings go onto the lane PR | none of its own | `eie-L2` (agent-5, auditor) | relayed `CTO AUDIT <pr> <head>` |

The write paths are disjoint, so the PACK, R2-AD and R2-BC PRs merge in any order.

Implementation lanes A-D (D4) are not yet defined. They are written at D3 from the admitted deltas. The pack's concurrency rule governs them: shared-owner changes serialize, or stack on the exact predecessor head.

Realization I close-out runs in parallel and takes priority over Realization II:

| Lane | What | Status at writing |
|---|---|---|
| **S10** | Bounded live sweep proof on the rail (real Perplexity `sonar`/`low`, $1 cap, at most 10 plasticos Facility records). Operator decisions D11, D12 | running; relay approved by the operator in-session |
| **N12** | P05 remaining cause: CEG answers the synthneutral Station sync with `ExecutionError` (#524 merged; CEG #652 merged at `84bd422`) | running |

## 3. Runbook

The CTO checks in every ten minutes, or every seven minutes or less while a PR head awaits audit. Each check-in:

1. Runs `cto_campaign.py --workspace <eie> tick` and acts on the delta.
2. Reads each pool agent's transcript (list_events, kinds `assistant`/`result`) for `CTO-STATUS`, `CTO-QUESTION` and `CTO-BLOCKER` lines.
3. Answers a question when policy or evidence settles it. Otherwise it runs `decide ask` to the operator.
4. Relays every new campaign PR head to the auditor: `CTO AUDIT <pr> <head>`.
5. Classifies every red required check with `ci_triage.py classify`, then routes it: code findings to the lane owner, anything else upstream or to the operator.
6. For a lane that touches rail behavior, runs `tests/e2e/gate_loop/rail.py run --profile ed25519 --cases <cases>` on the CTO's local rail at the PR's live head, before any merge.
7. Merges a PR the moment every applicable condition holds at the same live head (D10):
   - required CI is green, `mergeable_state` is neither `behind` nor `blocked`, and no review thread is open;
   - for every lane PR, discovery lanes included, the audit is PASS (the CTO's own PACK PR has no auditor);
   - for a rail-changing lane, the step 6 rail cases pass.

   The command is:
   ```bash
   "$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/stack_safe_merge.py" \
     --repo Quantum-L9/Enrichment.Inference.Engine --pr <n> --head-sha <live sha> --run
   ```

### Agent launch

Launch only an agent that carries the canonical child prompt:
```bash
"$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/cto_mode.py" launch-spec \
  --cto-session session_01FYrDGXxmuAZbwsn2XV6M1m --lane-repo Quantum-L9/Enrichment.Inference.Engine \
  [--lane-repo <read-only peer> ...] --model opus --title <title> --tag lane:<lane> \
  --tag campaign:eie-capability-realization --brief <brief.md>
```
Pass its `create_session` unchanged. The child's first actions are role registration and `/coding-agent` mode ACTIVE. A brief must carry a `## SPEC` section and a `## PUBLISH` section that names `PR_REMEDIATE=0 make pr`.

### Publication

Every lane publishes through the governance `pr` target, as two separate calls:
```bash
"$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/l4_local.py" authorize-release
PR_REMEDIATE=0 make -C "$HOME/.cursor-governance" pr WS="$PWD"
```

### Operator decisions

```bash
"$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/cto_campaign.py" --workspace <eie> decide ask --id D<n> --question "..." --option "A:..." --recommended A
"$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/cto_campaign.py" --workspace <eie> decide answer --id D<n> --answer A --note "operator <date>: '<verbatim>'"
"$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/cto_campaign.py" --workspace <eie> decide push
```
After each new decision, re-export `decisions.json` and `DECISIONS.md` into this directory.

## 4. Acceptance, by gate

| Gate | Rows | Proof |
|---|---|---|
| D2 | A01-A06, B01-B06, C01-C06, D01-D06 written as executable specs with frozen thresholds | the lane discovery PRs, audited |
| D4 | the same rows executed against admitted deltas, with per-case baseline/candidate deltas | lane PR test receipts |
| D5 | X01: Realization I sweep, corrective retrieval and schema publication unchanged. X02: combined-head invariants. X03: pinned Gate/CEG/Odoo seams re-run. X04: excluded capabilities stay off. X05: a no-benefit candidate is retired or no-op | `cto_integrate.py` pass receipt naming the proven heads; rail receipts |
| D6 | closure ledger | this directory, final commit |

Values are reported as measured; no PASS is fabricated. Vendor cost and business outcome stay **UNKNOWN** until a separately authorized live proof (S10 is the only one authorized so far).

## 5. Open residuals carried from Realization I

- **P05, P22, P30** (synthneutral graph sync): lane N12 is diagnosing the remaining `ExecutionError`. If the fix belongs to CEG, it goes to the CEG campaign through the operator.
- **S10**: the live proof is in flight. Real invoice spend is UNKNOWN; EIE's ledger counts tokens only.
- **Production sweep consumer** `odoo-plasticos-v1`: an IB-Odoo_19 owner task (D9.5).
- **Governance friction** (session-debt ledger):
  - the coding-agent binding hook crashes on shell tokens such as a bare `/`;
  - the auto-mode classifier denies the egress relay, so the operator must approve it in-session.
