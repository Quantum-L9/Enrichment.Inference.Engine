# Blockers: development versus production release (OD-9)

**Development blockers** stop a unit or a proof inside this campaign. **Production-release blockers** never stop this
campaign. No production activation is authorized here (OD-12), so they are recorded with an owner and left open.

## Development blockers

| Id | Blocker | Blocks | Clears when | Owner |
|---|---|---|---|---|
| D-1 | No tenant mapping exists for any Odoo association (F-5). The campaign may not invent one (OD-14 §3). | W4-M, W3-M, W5-P, R11 consumer witness | The operator answers G3 (UP-2). Until then, units use the synthetic test tenant pattern. | Operator as domain owner |
| D-2 | Write authorization is missing for Gate, Odoo or CEG. | The corresponding W unit | That repository's G2 answer. | Operator |
| D-3 | The G0 decisions UP-1, UP-3, UP-4, UP-5 and UP-6 are unanswered, so the contract cannot be frozen. | W1, W2, W3, W4-S | G0. | Operator |
| D-4 | The rail needs Neo4j **Enterprise** in the test environment, for the per-type uniqueness constraint. The test images are already Enterprise (CEG `docker-compose` `neo4j:5-enterprise`; `tests/conftest.py:175` `neo4j:5.18-enterprise`). G1 confirms that the EIE seam CI job (`.github/workflows/ci.yml:683-730`) runs that image. | W5 | G1 confirms. A local run needs the same image. | — |
| D-5 | Gate's three node registries plus the consumer caller policy must list the action in the **rail** config (`tests/e2e/docker/node_registry.rail.yaml` and the rail env). This is test config, not production. | W5 | W2 includes the rail registry. W5 sets the rail caller policy in its fixture. | W2 / W5 |
| D-6 | A shared-file textual conflict with #532 or #534 found at G1(c). | W3 publication only | W3 stacks on that PR's exact head (`PR_STACK=auto`). There is no wait (OD-14 §5). | CTO |

## Production-release blockers (recorded, not worked)

| Id | Blocker | Evidence | Owner |
|---|---|---|---|
| P-1 | Production Neo4j must be Enterprise 5.7+ for relationship evidence sync. Otherwise sync fails closed (`ExecutionError`) and writes nothing. | CEG `generator.py:1337-1351`, `handlers.py:5478-5490`; CEG `system-state.md` pending operator action | Operator (infrastructure; not authorized here) |
| P-2 | The three Odoo CEG pack-name system parameters (`facilities`, `facility_id`, `processed_polymers`) are unset in production. Live Facility `sync` refuses, so the endpoint nodes do not exist from Odoo in production. | Odoo `gate_sync.py:16-18`, :145-155; `graph_sync_data.xml:23` | Odoo admin, from the operator-published production pack |
| P-3 | The production plasticos pack (operator-published, not this repository's design pack) needs the G3 declaration, including `refnamespace: res.partner`, plus the EIE mirror in the deployment. | IC-6; CEG `docs/runbooks/domain-pack-publish.md` | Operator / domain owner |
| P-4 | Production Facility nodes written by any writer other than Odoo's `res.partner:<id>` sync may not match the namespace (F-7). This is **UNKNOWN** until the production graph is inspected. | CEG `generator.py:1198-1235` | Operator (read-only inspection first) |
| P-5 | Gate deployment config: the consumer key `odoo-plasticos-v1` lists the action in `L9_KEY_ALLOWED_ACTIONS_JSON`; `L9_REQUIRE_IDEMPOTENCY_FOR_ACTIONS` includes it; the production node registry lists it. CEG staging and production also need `L9_GATE_SIGNING_KEY_IDS` and Gate ed25519 signing (GATE-KEY-01). | Gate `.env.example:135-151`; CEG `system-state.md` | Operator |
| P-6 | EIE deployment: `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED`, `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON={"odoo":["odoo"]}`, and `observed_association_send_enabled` all on. | CONTRACTS §5 | Operator |
| P-7 | **No retraction.** Deactivating, deleting or expiring an exclusion in Odoo does not remove the CEG edge. CEG's `exclusion_check` would keep excluding. Production use needs a retraction contract, or `expires_at` with a confirmed meaning (UP-5), decided by the domain owner. | UP-8; IC-5 | Operator / domain owner |
| P-8 | The Odoo association cron is created `active=False`. Activating it, and choosing the company allow-list, is a production decision. | UP-7 | Odoo operator |
| P-9 | No observation-time contract exists (F-8). If observation time must reach the graph, that is a CEG contract change, separately approved. | IC-5 | Operator / CEG owner |
| P-10 | CEG can attest only `enrichment-engine` as the writer (F-9). If the operator later requires CEG-side origin attestation, that is a Gate/SDK lineage-attestation change, not in this campaign. | IC-9 | Operator |
