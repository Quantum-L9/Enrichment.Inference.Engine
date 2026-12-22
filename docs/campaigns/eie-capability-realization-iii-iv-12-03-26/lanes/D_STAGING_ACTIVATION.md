# Lane D: staging activation order (operator-run)

Runbook for the staging qualification of closed-load relationships (OPERATOR_DECISIONS §G, OD-28 and OD-29).
Nothing here is authorized for production. Every switch below ships off. An agent prepares and verifies; the
operator sets deployment values.

## Preconditions

| # | Precondition | How to check | Known today |
|---|---|---|---|
| 1 | CEG #807, EIE #606 and IB-Odoo_19 #827 are merged and deployed to staging | deployed revisions | all three merged (checked 2026-12-22: CEG `529efba`, EIE `99df3fa`, IB-Odoo_19 `68a2065` on `Staging`); deployment to staging UNKNOWN |
| 2 | The staging CEG pack declares the mapping: Facility `refnamespace: res.partner`, the `/v1/sync/transacted-with` endpoint, the Odoo `observedfrom` key | the pack the staging CEG serves | in CEG's design pack 1.7.0 (CEG #821, merged as `b82eb3e`, with #804 as `34dc8a9`; checked 2026-12-22); the operator publishes the staging pack from it |
| 3 | EIE's published `domains/plasticos` cartridge carries the same declaration | `python -m scripts.domain_spec_operator show-effective`; `tests/contracts/test_observed_association_mirror_contract.py` | in cartridge 0.6.5, published in the repository store (BLOCKERS D-7, disposition of 2026-12-21); holds in staging once EIE is deployed with it |
| 4 | Staging Neo4j is Enterprise 5.7+ with GDS | `CALL dbms.components()` | UNKNOWN |
| 5 | Gate's staging caller policy lists `observed-association-ingest` for the Odoo consumer key, with idempotency required | Gate staging config | UNKNOWN |
| 6 | Odoo publishes Facility nodes to staging (`plasticos.gate.graph_sync_mode`, the three pack-name parameters) | Odoo system parameters | UNKNOWN |
| 7 | The Gate-attested node name of the Odoo consumer | Gate staging registry | `odoo` in the rail; staging UNKNOWN |

Stop at the first precondition that does not hold.

## Order

Each step is verified before the next. The order matters where noted.

1. **CEG** (environment):
   `RELATIONSHIP_WITHDRAWAL_ENABLED=true`, `WITHDRAWN_EDGES_EXCLUDED_ENABLED=true`,
   `GDS_TENANT_SCOPED_PROJECTION_ENABLED=true`, `GDS_PROJECTION_EVIDENCE_FILTER_ENABLED=true`,
   `GDS_PROJECTION_QUALIFIED_EVIDENCE_ENABLED=true`, `COMMUNITYMATCH_SINGLETON_AS_UNKNOWN_ENABLED=true`,
   `OBSERVED_ASSOCIATION_REQUIRED=true`. `RELATIONSHIP_SYNC_ENABLED` is already on by default.
   CEG's withdrawal flag goes on **before** EIE's: with it off CEG refuses the versioned rows.
2. **EIE** (environment): `OBSERVED_ASSOCIATION_SEND_ENABLED=true`, `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED=true`,
   `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON={"odoo":["<attested Odoo node>"]}`, then
   `L9_RELATIONSHIP_WITHDRAWAL_ENABLED=true`.
3. **Odoo** (staging database): install `plasticos_relationship_publisher`; set
   `plasticos_gate.observed_association_company_ids`; set `plasticos_gate.observed_association_mode=shadow`;
   activate the cron `PlasticOS: Observed Association Drain`.
4. **Size the backfill.** Set `plasticos_gate.observed_association_reconcile=1`, wait one cron run, and read
   `plasticos_gate.observed_association_last_report`: closed loads, pair rows, unresolved endpoints. Nothing is sent
   in shadow. If the pair count is too small to qualify anything, stop and report it.
5. **Go live on staging.** Set `plasticos_gate.observed_association_withdrawal=1` (only after steps 1 and 2), then
   `plasticos_gate.observed_association_mode=live`.
6. **Run the community job once** in CEG (`trigger_gds`, `louvain_community`) after the first pairs are `sent`.

## What to record (the lane's share of the combined acceptance)

- One pair asserted (`SYNCED`, `MAPPING_VERIFIED_BY_CEG`), replayed, withdrawn (`WITHDRAWN`) and asserted again.
- The reconcile report's counts.
- R11, R12 and R13 on the staging graph: trading facilities share a community; no community spans tenants; a
  facility with no relationship scores 0.5 on `community_match`.
- The Louvain result carries `qualified_evidence: true` and `tenants`.

## Rollback

Set `plasticos_gate.observed_association_mode=off` (Odoo stops enqueuing and sending). EIE's and CEG's flags can
then go off in the reverse order. Edges already written stay; withdraw them from Odoo before turning withdrawal off
if they must not remain.

## Out of this runbook

Whether the relationship signal counts in live matching (OD-25 question 4). Odoo sends no `community_id` in a match
request, so no ranking moves until that is decided at the combined A+B+D qualification.
