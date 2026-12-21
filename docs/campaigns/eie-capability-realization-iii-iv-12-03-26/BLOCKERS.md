# Blockers: development versus production release (OD-9)

**Development blockers** stop a unit or a proof inside this campaign. **Production-release blockers** never stop this
campaign. No production activation is authorized here (OD-12), so they are recorded with an owner and left open.

## Development blockers

| Id | Blocker | Blocks | Clears when | Owner |
|---|---|---|---|---|
| D-1 | No tenant mapping exists for any Odoo association (F-5). The campaign may not invent one (OD-14 §3). The exclusion fixture is rejected (OD-15); the provisional fixture is the closed-load facility pair on `TRANSACTED_WITH` (UP-9), which needs the CEG Louvain findings P-11 and P-12 verified with the CEG CTO first. | W1, W4-M, W3-M, W5-P, R11 consumer witness | G3 admits UP-9. **Not admitted 2026-12-04 (OD-25):** UP-9 is the preferred candidate; G3 waits on the CEG CTO's dispositions for P-11, P-12 and the five OD-25 questions (routed under OD-26). Synthetic acceptance proceeds without G3 (OD-25). Odoo W1 stays deferred. | Operator as domain owner; CEG CTO for the dispositions |
| D-2 | ~~Write authorization is missing for Gate, Odoo or CEG.~~ **Cleared 2026-12-04 (OD-24)** for W2 (Gate), W3 and W5-S (EIE), W4-S (CEG, tests only) and IV rows 23–25 (EIE). Odoo W1 remains unauthorized and deferred (OD-25). | W1 only | G3, then a G2-ODOO answer. | Operator |
| D-3 | ~~The G0 decisions UP-1, UP-3, UP-4, UP-5 and UP-6 are unanswered.~~ **Narrowed 2026-12-04:** UP-1 is rejected (OD-15). UP-3, UP-4, UP-5 and UP-6 are **confirmed (OD-21)**. **G0 cleared.** C-K2 ratified (OD-22); #537's retirement ratified (OD-23). Fixture **values** wait on G3. | — | — | — |
| D-4 | The rail needs Neo4j **Enterprise** in the test environment, for the per-type uniqueness constraint. The test images are already Enterprise (CEG `docker-compose` `neo4j:5-enterprise`; `tests/conftest.py:175` `neo4j:5.18-enterprise`). G1 confirms that the EIE seam CI job (`.github/workflows/ci.yml:683-730`) runs that image. | W5 | G1 confirms. A local run needs the same image. | — |
| D-5 | Gate's three node registries plus the consumer caller policy must list the action in the **rail** config (`tests/e2e/docker/node_registry.rail.yaml` and the rail env). This is test config, not production. | W5 | W2 includes the rail registry. W5 sets the rail caller policy in its fixture. | W2 / W5 |
| D-6 | A shared-file textual conflict with an open PR found at G1(c). At `db2cf4bb` none exists: #531, #532, #534 and #537 are merged and W3 builds on them. | W3 publication only | W3 stacks on that PR's exact head (`PR_STACK=auto`). There is no wait (OD-14 §5). | CTO |

## Production-release blockers (recorded, not worked)

| Id | Blocker | Evidence | Owner |
|---|---|---|---|
| P-1 | Production Neo4j must be Enterprise 5.7+ for relationship evidence sync. Otherwise sync fails closed (`ExecutionError`) and writes nothing. | CEG `generator.py:1337-1351`, `handlers.py:5478-5490`; CEG `system-state.md` pending operator action | Operator (infrastructure; not authorized here) |
| P-2 | The three Odoo CEG pack-name system parameters (`facilities`, `facility_id`, `processed_polymers`) are unset in production. Live Facility `sync` refuses, so the endpoint nodes do not exist from Odoo in production. | Odoo `gate_sync.py:16-18`, :145-155; `graph_sync_data.xml:23` | Odoo admin, from the operator-published production pack |
| P-3 | The production plasticos pack (operator-published, not this repository's design pack) needs the G3 declaration (UP-9: `refnamespace: res.partner`, the `TRANSACTED_WITH` sync endpoint and the `observedfrom` key), plus the EIE mirror in the deployment. CEG `main` has no production plasticos tenant spec. | IC-6; CEG `docs/runbooks/domain-pack-publish.md` | Operator / domain owner |
| P-4 | Production Facility nodes written by any writer other than Odoo's `res.partner:<id>` sync may not match the namespace (F-7). This is **UNKNOWN** until the production graph is inspected. | CEG `generator.py:1198-1235` | Operator (read-only inspection first) |
| P-5 | Gate deployment config: the consumer key `odoo-plasticos-v1` lists the action in `L9_KEY_ALLOWED_ACTIONS_JSON`; `L9_REQUIRE_IDEMPOTENCY_FOR_ACTIONS` includes it; the production node registry lists it. CEG staging and production also need `L9_GATE_SIGNING_KEY_IDS` and Gate ed25519 signing (GATE-KEY-01). | Gate `.env.example:135-151`; CEG `system-state.md` | Operator |
| P-6 | EIE deployment: `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED`, `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON={"odoo":["odoo"]}`, and `observed_association_send_enabled` all on. | CONTRACTS §5 | Operator |
| P-7 | **Relationship-evidence withdrawal lifecycle (OD-16).** No withdrawal path exists for relationship evidence in EIE, Gate or CEG: CEG relationship sync is `MERGE … ON CREATE SET` keyed by `(_tenant, evidence_ref)`. The direction is set (OD-16): the source owner (Odoo) decides invalidity; EIE translates the affected contribution via Gate; CEG reconciles, persists and recomputes; one withdrawn contribution never destroys an independently supported edge; duplicate and stale withdrawals are safe; matching and scoring stop consuming invalidated evidence. Before any new mechanism, assess with the CEG CTO whether CEG D3 (JOINT; scalar and inferred evidence, `CENSUS.md:156,190-198,573`) can be reused or generalized. D3 as recorded does **not** cover relationship evidence, and OD-16 forbids assuming it does. `expires_at` is no substitute: CEG honours it in **scoring only**, never in gates or GDS. UP-9 still needs withdrawal for a facility deactivated, a partner merged or archived, or `is_facility` changed. | OD-16; IC-5; CEG sync generator | Odoo owner (invalidity), EIE (translation), CEG CTO (reconciliation) |
| P-8 | The Odoo association cron is created `active=False`. Activating it, and choosing the company allow-list, is a production decision. | UP-7 | Odoo operator |
| P-9 | No observation-time contract exists (F-8). If observation time must reach the graph, that is a CEG contract change, separately approved. | IC-5 | Operator / CEG owner |
| P-10 | CEG can attest only `enrichment-engine` as the writer (F-9). If the operator later requires CEG-side origin attestation, that is a Gate/SDK lineage-attestation change, not in this campaign. | IC-9 | Operator |
| P-11 | **CEG Louvain is not tenant-scoped.** `_run_louvain` projects every `Facility` node and `TRANSACTED_WITH` edge in the domain database, with no `_tenant` and no evidence-state filter, and writes `community_id` unweighted. Several tenants in one database share communities, and withdrawn, expired or negative evidence still counts. Whether the job runs in any deployment is UNKNOWN. Must be verified with the CEG CTO before G3 admits UP-9. | CEG `engine/gds/scheduler.py:735-797`, :775-779 | CEG CTO (finding routed, not changed here) |
| P-12 | **Publishing any `TRANSACTED_WITH` edge changes scores for facilities with none.** `community_match` scores null 0.5, equal 0.92 (bias), else 0.2. After Louvain runs, an edgeless facility is a singleton community (I, GDS default) and scores 0.2 instead of 0.5 when the query supplies `community_id`; a null query side still scores 0.5. The size of the delta must be **observed** (ACCEPTANCE R13), not assumed. | CEG plasticos pack :506-515; `engine/scoring/assembler.py:674-725` | CEG CTO, domain owner at G3 |
| P-13 | **CEG ledger discrepancy (OD-17).** CEG's `CENSUS.md` still records D3 as pending and has no D4 (only M2-L7 "obligation recovery", `:468-482`, :572). The operator's coordination inputs "CEG D3: JOINT" and "CEG D4: A" are routed to the CEG CTO to reconcile and record. This pack records nothing in CEG. | CEG `docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/CENSUS.md` | CEG CTO |

## Dispositions of 2026-12-20 (Lane D; OPERATOR_DECISIONS §G)

The rows above are kept as written. This table says where each one stands after OD-28 and OD-29.

| Id | Disposition | What is still open |
|---|---|---|
| D-1 | **Cleared for staging qualification.** G3 admits UP-9 (OD-29 item 1). | The mapping is proven on CEG's PlasticOS pack in memory (CEG #807). The spec files do not carry it yet: CEG's design pack is owned by CEG #804 and EIE's `domains/plasticos/spec.yaml` by EIE #603, so each edit stacks on that PR. W3-M and W5-P follow those edits. |
| D-2 | **Cleared.** G2-ODOO answered (OD-29 item 2). | W1 is being built in IB-Odoo_19. |
| P-3 | Unchanged: the operator-published production pack still needs the declaration. | Operator. |
| P-7 | **Narrowed.** Withdrawal v1 exists in EIE (#548) and CEG (#666), both default off. | The Odoo side (W1 amendment) and an end-to-end withdraw case on the rail. Activation order: CEG's flag before EIE's. |
| P-8 | Unchanged: the cron ships `active=False`. | Odoo operator. |
| P-11 | **Answered in code, default off.** Tenant scope and expiry were opt-in already; CEG #807 adds `gds_projection_qualified_evidence_enabled` for negative, reported and inferred evidence. Edges stay unweighted. | CEG #807 is open. Deployed flag values are UNKNOWN. |
| P-12 | **Measured on the PlasticOS pack.** 0.5 before Louvain, 0.2 after with defaults, 0.5 after with `communitymatch_singleton_as_unknown_enabled`. | Whether the signal should count in live matching (OD-25 question 4). |

**W5-P is not run.** The rail needs the Constellation.Gate seam harness, which is not among this session's
repositories, and a CEG peer pin that contains #807. R11, R12 and R13 are recorded from CEG's own real-graph
witness instead (CEG `tests/integration/test_plasticos_relationship_intelligence.py`), which starts at CEG's `sync`
handler, not at Gate.

## Finding of 2026-12-20, second pass: W3-M cannot be published (D-7)

The rows above are kept as written. This is a new blocker, found when the mirror edit was tried.

| Id | Blocker | Evidence | What clears it |
|---|---|---|---|
| D-7 | **A published EIE cartridge cannot carry a relationship endpoint.** EIE's native schema requires `targetnode` and `idproperty` on every `sync.endpoints[]` entry, so the admitted `/v1/sync/transacted-with` endpoint (`targetedge`, `fromnode`, `tonode`, `observedfrom`) is refused at publication. The run-time resolver does read it: in `local`, `dev` and `test`, where an unpublished spec is allowed, the same file loads and the mapping resolves, which is how the synthetic-tenant proof passed. Staging and production require a published spec. | `app/engines/domain_spec_schema.py` `_sync`; `python -m scripts.domain_spec_operator publish` on `domains/plasticos/spec.yaml` plus the UP-9 text, in an isolated scratch store: `{"status": "refused", "error": "sync.targetnode must be a nonempty string"}`. `scripts/check_domain_compatibility.py` against CEG #821's pack reports `eie_native: Failed` with the same reason. `packet_router.requires_published_specs`, `UNPUBLISHED_SPEC_ENVIRONMENTS`. | An EIE change, not yet authorized: the native schema admits the grammar `app/engines/observed_association_contract.py` already resolves (relationship endpoints, `observedfrom`, `refnamespace`), and the pair rule set (`eie-ceg-sync/v2`, hash-pinned in `tests/fixtures/ceg/plasticos.pair.json`) says how a relationship endpoint is compared with CEG's. Both sit on #603's files. Then W3-M (cartridge 0.6.5, CEG pin moved to the pack change) and W5-P. |

**Consequences.** W3-M is not done and W5-P is not written. The CEG side of the mapping is published as CEG #821
(pack 1.7.0, stacked on CEG #804). Staging activation ([lanes/D_STAGING_ACTIVATION.md](lanes/D_STAGING_ACTIVATION.md))
stops at its precondition 3 until D-7 is cleared: EIE in staging would skip every Odoo association with
`observed_association_skipped_*`, because its published cartridge declares no mapping.

## Disposition of 2026-12-21: D-7 cleared in this repository, W3-M done

The rows above are kept as written.

| Id | Disposition | Observed |
|---|---|---|
| D-7 | **Cleared in EIE.** The native schema admits a relationship endpoint and `refnamespace`, and refuses a malformed one. It parses nothing itself: `observed_association_contract.mapping_declaration_defect` applies the resolver's own rules. `eie-ceg-sync/v2` compares a relationship endpoint by exact equality: method, `targetedge`, `fromnode`, `tonode`, `batchstrategy`, the set of `observedfrom` entries and both labels' `refnamespace`, and each side's mapping must resolve. No document settled that comparison, so the strictest rule was taken. | `python -m scripts.domain_spec_operator publish` on `domains/plasticos/spec.yaml` 0.6.5: `published_local_store_only`, sha256 `4c5e27e4`. That is the repository's own store, not an environment. |
| W3-M | **Done.** Cartridge 0.6.5 mirrors CEG's pack 1.7.0. The CEG peer pin and the vendored pack moved to CEG main `596284db`. | `scripts/check_domain_compatibility.py` against that CEG checkout: verdict `pass`, `endpoints_checked: 2`, no defects, EIE native `Passed`, CEG native `Passed` ("Domain 'plasticos' admitted (1.7.0)"). Exit 2, as for every earlier pair: CEG's approval receipt is `Unknown`. |

**Still open.** W5-P is not run. No environment serves cartridge 0.6.5 until EIE is deployed with it, and every
flag stays off. CEG's pack 1.7.0 refuses a Facility id that is not `res.partner:<id>`, on node sync as well, so P-4
(ids written by another writer) must be settled before a deployment serves that pack.
