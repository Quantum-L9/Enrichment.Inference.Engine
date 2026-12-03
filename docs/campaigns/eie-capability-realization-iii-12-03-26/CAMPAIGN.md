# EIE Capability Realization III: executable discovery and guarded realization plan

Campaign ID: `eie-capability-realization-iii-odoo-first-observed-relationships`
Mode: `REVISION_BOUND_DISCOVERY_COMPARISON_AND_CANDIDATE_REALIZATION_PLAN`
State: `DISCOVERY_READY; IMPLEMENTATION_CONDITIONAL; NOT_EXECUTION_ADMITTED`
Target: Quantum-L9/Enrichment.Inference.Engine, with Gate/Odoo/CEG source dependencies.

## Mission

Recover provider-neutral observed relationship evidence from actual CRM source associations, prioritize Odoo, retain existing HubSpot/Salesforce adapters, obey Gate-only ingress without exceptions, and deliver an independently reproducible proof that the graph received and used an authorized observed relationship. Minimize code and infrastructure; avoid shadow adapters or extra services. N-ary inference and hierarchical synthesis remain deferred.

## Workstream 0: coordinate and rebind (no code)

1. Refresh immutable HEADs and source files for EIE, Gate, Odoo `Staging`, CEG, and `.github` authority; do not use the pack's December 3 SHAs as current reality later.
2. Resolve applicable canonical authority and verify the actual GAR observer projection if the producer is available. If unavailable, preserve Unknown and limit conclusions.
3. Inventory open PRs and active Campaign I operational-acceptance and Campaign II changed files, exact heads, tests, pending merges, and every shared write surface. Preserve immutable campaign acceptance baselines.
4. Complete `SOURCE_CENSUS.md` per lane with declared intent -> actual implementation -> runtime caller -> configuration -> contract -> persistence -> consumer -> measurable outcome. Each missing link receives an explicit disposition.
5. Read Odoo's actual source models and relations, Odoo tenant + company record rules, CEG's tenant pack, Gate owner map and registered manifest actions; confirm intended source association types and identities.
6. Produce a signed-off option comparison A vs B (`ARCHITECTURE.md`). If the necessary Gate action is unknown/unowned, do not guess, implement or advertise it.

## Workstream 1: Odoo Gate ingress and provider inventory (read-only discovery)

- Inventory EIE's `CRMClientBase`, Odoo XML-RPC connector, HubSpot/Salesforce import registration, `FieldMapper`, writeback orchestrator and any external caller paths.
- Prove `OdooClient` is optional outbound; locate its live callers and activation levels. Reconcile naming so 'adapter enabled' cannot be mistaken for 'EIE ingested associations via Gate'.
- Inventory Odoo's canonical SDK bridge, sync-identity policy and source-specific ingestion options. Document which current Gate action payload/owner can carry associations without extending schema.
- Establish at least two candidate Odoo source relationship classes and negative evidence cases. Use synthetic data first; no real credentials required for this discovery.

## Workstream 2: observed relationship proof (offline, isolated)

- Reuse source-tested relationship mapping/graph-sync behavior from EIE and CEG. Preserve exact CEG observed association mapping, provenance, stable evidence IDs and typed status results where semantics match; use no fabricated HubSpot association API in the Odoo path.
- Compare Option A and Option B on source-truth, policy, mapping, replay, graph ack, score utility and incremental code/operational cost.
- Write paired deterministic contract tests before admitting implementation. A successful test must be able to fail if the adapter bypasses Gate, swaps tenant identities, drops provenance, fabricates success on an error, or maps an undeclared source relation.
- If Option A passes every necessary contract, mark the EIE processing hop `NOT_NEEDED` and produce a scoped Odoo/CEG owner handoff. Do not force an EIE new action merely to satisfy campaign branding.

## Workstream 3: minimal realization (REQUIRES independent owner authorization)

- Option A: Odoo-only source producer + existing Gate `sync` route + CEG tenant reviewed mapping, bounded by separate write access for Odoo/CEG. EIE remains unchanged unless an EIE-owned behavior is actually missing.
- Option B: implement an EIE provider-neutral verified-association conversion seam, a rigorously bounded incoming action *after* Gate owner registration/contract and Odoo caller admission. Preserve `HubSpotClient`, `SalesforceClient`, and existing `OdooClient` behavior. Cross-repo implementation must be separately authorized by each repository owner; GitHub connection availability is not a grant.
- Use one current native PR publication flow after owner-specific verification; this pack does not invent shell commands or authorize direct pushes, merges or deployment.
- Keep tests and code on separate PRs when independent. If modifying shared packet-router, action manifests or tenant mappings, serialize and rebase on exact merged predecessor head. Never run two agents concurrently on the same authoritative symbol.

## Workstream 4: integrated proof (controlled)

Odoo source fact -> Odoo sole SDK bridge -> live Gate admission/routing -> (EIE if contract requires) -> CEG `sync` -> durable graph edge -> acknowledged source-to-edge evidence -> one consumer graph query/score outcome. Use a disposable Odoo DB and Neo4j with test tenant and synthetic account IDs. The witness proves network routing and graph persistence, not production availability or commercial lift.

A separate operational pilot with authentic Odoo data requires tenant scope, auth/permission proof and consent; no live business mutation, inference/simulation of purchase intent, paid calls or autonomous association enumeration unless explicitly authorized. Implement no autonomous background process by default.

## Exit dispositions

Each lane must end with exactly one: `ACTIVATE_MINIMAL_PATH`, `CONSOLIDATE_IN_EXISTING_OWNER`, `RELOCATE_TO_ODOO_OR_CEG`, `RETIRE_REDUNDANT_PATH_AFTER_PROOF`, `DEFER_EXPLICITLY`, or `BLOCKED_UNKNOWN`. Never equate a green test with production deployment. Every finding must have a disposition and source evidence. No partial finding disappears.

## Relationship to other campaigns

**Campaign I operational acceptance** may proceed independently on its pinned releases; this campaign must not change its environments or claims. **Campaign II discovery** may run independently, but shared implementation paths (`packet_router.py`, `handlers.py`, `app/main.py`, CEG tenant mapping, Odoo Gate bridge) require a write-set conflict check before concurrent coding. Gate's ownership registration, EIE's advertised actions, and CEG's tenant spec are upstream admission prerequisites, not downstream shortcuts.

## Deliverables expected from Claude Code/CTO

1. Rebind receipt (every repository SHA; current authority; current open PRs; scoped code cites).
2. Odoo source-relation inventory with allowed/rejected association candidates.
3. Option A/B decision memo with a failing witness for any claimed necessity of Option B.
4. Typed trust-boundary and route diagram; no new action unless admitted.
5. Red/green paired offline test evidence and safe real-rail integration receipts.
6. Minimal PR(s) from the actual owners, if and only if the owner approves implementation.
7. Consumer-use measurement (source association -> graph edge -> reader/score delta).
8. Explicit no-change preservation evidence for both deferred capabilities and HubSpot/Salesforce adapters.
9. Residual/blocked table and next smallest step. No automatic deployment claim.
