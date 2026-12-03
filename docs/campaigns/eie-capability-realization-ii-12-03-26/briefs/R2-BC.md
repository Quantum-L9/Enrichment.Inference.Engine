# Lane R2-BC — Realization II: Lane B (inference rules) and Lane C (provider intelligence) discovery

Branch: `agent/eie/r2-bc-discovery` from freshly fetched EIE origin/main.
Contract id: eie-r2-bc.
The pack itself is committed by lane R2-AD under docs/campaigns/eie-capability-realization-ii-12-03-26/. Do not commit the pack files. Write only your lane files below, and cite the pack by path.

## OBJECTIVE
1. Write the Lane B (inference-rule consolidation) inventory and D1/D2 specification as docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/B_INFERENCE_RULES.md:
   - Enumerate every rule in app/services/inference_rule_registry.py with its inputs, output, conditions, units, provenance, domain ownership, confidence and current equivalent. The equivalents are the active app/engines/inference_bridge_adapter.py, the published cartridge rules, and the inference bridge.
   - Classify each rule as duplicate, useful-missing, invalid, domain-owned or unknown. Route domain rules to their domain owner; PlasticOS is never embedded in the generic engine.
   - Give the candidate disposition and the B01-B06 specifications. Cover cascade rejection, conflicts, missing premises, type/unit mismatch, cycles, tenant/domain isolation and deterministic provenance, with zero extra provider calls.
2. Write the Lane C (provider intelligence) inventory and D1/D2 specification as .../lanes/C_PROVIDER_INTELLIGENCE.md:
   - app/services/enrichment/waterfall_engine.py (test-only constructors) against the active path: handlers → enrichment_orchestrator.enrich_entity → services.perplexity_client.
   - Re-enumerate the historical F17-ARCH004 blockers exactly:
     - the incompatible provider config list/dict;
     - the provider/key and api_url/base_url naming;
     - missing provider registrations;
     - the unread enrichment_sources.yaml;
     - the incompatible domain mapping;
     - inert quality thresholds;
     - unread per-provider settings;
     - the dead fallback mode.
     Mark each as current, fixed or stale.
   - Inspect provider quality scoring, source selection, the active convergence provider path against the single-entity path, the cost tracker, and the S10a model/context clamp (app/core/sonar_clamp.py, #522). Do not assume they share a provider seam.
   - Give the candidate disposition and the C01-C06 specifications, using scripted providers (timeout, unavailable, malformed, low quality, conflicting, success). Measure admitted evidence, calls, tokens, estimated cost and latency. No new provider integration and no paid call.
3. Write .../lanes/BC_OVERLAP.md: the overlap matrix for B and C against A and D (as far as you can see them) and against the open PRs, naming the owner and predecessor for every overlap.

## WRITE PATHS
docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/B_INFERENCE_RULES.md, .../lanes/C_PROVIDER_INTELLIGENCE.md, .../lanes/BC_OVERLAP.md. Nothing else.

## SPEC
- docs/campaigns/eie-capability-realization-ii-12-03-26/CAMPAIGN.md and ACCEPTANCE.md (the pack). Read them from the PACK branch `cto/eie-r2-campaign-pack` (PR #526), or from main once it merges, and verify them with `sha256sum -c SHA256SUMS` in that directory. The lane base is origin/main, which does not carry the pack until #526 merges.
- Every rule in lane B and every provider candidate in lane C has an eight-stage trace, observed/inferred/unknown labels, a disposition, an exact proposed delta or a no-op/retire rationale, and executable B01-B06 / C01-C06 specs with frozen thresholds and metrics.
- No file outside the write paths changes. make check passes.

Brief-Kind: builder
Campaign: eie-capability-realization (Realization II, operator decision D13) · CTO session: session_01FYrDGXxmuAZbwsn2XV6M1m

ROLE: you are a coding agent in the CTO's fixed pool. You have no CTO, coordination, integration or merge authority.

CODING-AGENT PROJECTIONS: your first action is to enable /coding-agent mode: projection l9.projection/coding-agent-execution@1, bound through coding_agent_mode.py (never the l9-coding-agent skill), against a Quantum-L9/.github checkout with non-shallow history. Make no change until the mode reports ACTIVE. If it reports BLOCKED, write CTO-BLOCKER.

REPORTING: write lines prefixed CTO-STATUS:, CTO-QUESTION: or CTO-BLOCKER: in your own transcript. Never use a cross-session send tool, and never address the operator. After a CTO-QUESTION, continue everything that does not depend on it.

REPOSITORIES: attach with add_repo (push), clone and register_repo_root:
- Quantum-L9/Enrichment.Inference.Engine: your lane; docs only.
- Quantum-L9/cognitive.engine.graphs and Quantum-L9/constellation.gate: read-only, inspected only where a feedback or consumer contract needs it.

SCOPE AND GATE (D13): this lane is Phase 0 and gates D0-D2 only. It is READ-ONLY discovery of the EIE codebase, documented in Markdown under the write paths below.
- No product code, no test code, no fixture or migration changes in this lane.
- Comparative tests are SPECIFIED (fixtures, oracle, frozen thresholds, metrics), not implemented.
- D3 implementation admission comes later, under separate operator authorization.
- No paid calls, and no edits to Gate, CEG or Odoo.
- Hierarchical synthesis, n-ary inference, CRM adapters, observed relationships, scoring relocation and autonomous agents are excluded.
- Preserve Realization I: sweep activation, the corrective planner signal and governed schema publication.
- Base: freshly fetched EIE origin/main. Record its exact SHA as the baseline. Open PRs at brief time: #488, #500, #502, plus Realization I close-out lanes N12 (P05 synthneutral sync) and S10 (live proof docs). Record their heads and touched files in your overlap notes.

METHOD (from the pack; apply it to each of your lanes):
- Trace each candidate through eight stages: intent, implementation, caller, config, contract, persistence, consumer, measurable outcome.
- Inventory every symbol and test, including indirect callers and operator roots. Do not rely on import reachability alone.
- Label every statement observed, inferred or unknown.
- Compare the code against each historical finding in the pack and dispose of stale findings explicitly.
- Classify each candidate as activate, complete, consolidate, relocate, retire, defer or blocked. No candidate must be activated merely because it exists.
- For each candidate:
  - give the proposed smallest sufficient delta as exact files AND symbols, data stores, config keys, contracts and fixtures;
  - list the comparative test witnesses (A01-A06, B01-B06, C01-C06, D01-D06 from ACCEPTANCE) as executable specifications, with frozen thresholds and metrics.
- Build an overlap matrix against the other Realization II lanes and the open PRs, naming the owner and predecessor for every overlap.

## PUBLISH
Commit with pathspecs only. Then run `"$HOME/.cursor-governance/.venv/bin/python" "$HOME/.cursor-governance/ops/autonomy/l4_local.py" authorize-release` (run `begin` with this lane's contract id first if nothing has begun). Then, as a separate call, `PR_REMEDIATE=0 make -C "$HOME/.cursor-governance" pr WS="$PWD"`; the publish command is `PR_REMEDIATE=0 make pr`. Own the PR to green, then report `CTO-STATUS: ready-to-merge <pr> <head sha>`. Never merge. The independent auditor will check that your inventories are complete against the code.

OPERATOR DECISIONS (binding):
- D7: activate dormant and nearly finished components; a missing seam is work.
- D8: hierarchical synthesis is deferred; preserve F4 (graph-return never launches converge, sweep or provider calls); reuse existing pathways, with no parallel orchestration.
- D10: the CTO merges campaign PRs when ready.
- D11: Perplexity testing only on sonar/low with a $1 cap; no reasoning models.
- D13 [2026-12-03 ~13:40 EST]: the operator uploaded EIE_Capability_Realization_II ("This is where the campaign continues on to from here"). Run Phase 0 and D0-D2 now. Commit the pack as the campaign spec, then do read-only discovery for lanes A-D, baseline fixtures and offline paired-test specifications, with thresholds frozen before candidate results. Use isolated worktrees and deterministic doubles; no paid calls and no production enablement. D3 implementation admission returns to the operator for separate authorization. Realization I close-out continues in parallel.

THE PACK: README.md, CAMPAIGN.md and ACCEPTANCE.md in this directory (verify with `sha256sum -c SHA256SUMS`). At launch, the pack was delivered to the agent as a base64 zip (sha256 7b23f73710309a46ebb44ae1f4aa9151fe398586b848a943bca21a25c00e4fc5).
