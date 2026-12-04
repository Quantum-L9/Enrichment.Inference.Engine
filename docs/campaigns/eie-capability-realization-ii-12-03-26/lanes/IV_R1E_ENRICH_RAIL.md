# IV-R1E — single enrichment through Gate (rail case `enrich_single`)

Campaign IV row 1 ("Single enrichment, Implemented but acceptance incomplete") named
the missing Gate-rail receipt for `enrich` as a proof gap. This lane adds it, test-only:
`tests/e2e/gate_loop/rail.py` case `enrich_single`, results `IV-R1-E1..E3`.

Provider: deterministic (`L9_ENVIRONMENT=test`, rail deviation D-1,
`app/services/deterministic_provider.py`). No relay, no key, no paid call.

## Results

| Id | Assertion | Evidence read |
|---|---|---|
| IV-R1-E1 | Consumer `odoo-gl` calls `enrich` on plasticos. Gate routes it to `enrichment-engine` and returns a response it signed (`gate-gl`, verified against Gate's key). The response carries every requested field and its provenance. EIE persisted it. Plain `enrich` made no graph write: Neo4j holds no Facility for the entity (auditor finding on #546). | Driver result; Gate `gate.completed` for the request's root; `enrichment_results` row; Neo4j read after the graph leg's window. |
| IV-R1-E2 | Unauthorized callers are refused by Gate before dispatch: `op-gl` (a consumer whose policy omits `enrich`: 403 `action_not_permitted`) and `rogue-gl` (a key Gate does not hold: 400 `invalid_transport_packet`). Neither reaches EIE. | HTTP status and code; no `gate.completed` for the request packet; no `enrichment_results` row. NOT_RUN unless the positive control held: `odoo-gl`'s own `enrich` was routed and signed by Gate. |
| IV-R1-E3 | Consumer `odoo-gl` calls `enrich-and-sync` through Gate and receives a signed completed response. The Facility row takes the documented two-writer path: EIE records `graph_write_requires_converge` for the entity, and Neo4j holds no Facility for it. | Driver result; EIE log for the entity; Neo4j read. |

**Provenance on `enrich`.** The response carries it at three levels, all asserted:
Gate's packet provenance (`resolved_by_gate`, `requested_action: enrich`,
`original_source_node: odoo`); `feature_vector` (`fields_enriched` and
`per_field_confidence` for each requested field); and `enrichment_payload.raw`
(the provider, `deterministic`, and the fields it produced, each equal to the value
returned; a requested field it did not produce is the request's own value, unchanged).
The `<field>_provenance` companions belong to converge and graph-sync rows, not to the
`enrich` response.

The verdict logic is two pure functions, `judge_enrich` and `judge_refusal`, unit-tested
without a rail in `test_rail_harness.py` (each broken check fails exactly that check).

## IV-R1-E3 (`enrich-and-sync`)

1. **Gate policy.** The rail's caller policy (`compose.gate_loop.yml`,
   `L9_KEY_ALLOWED_ACTIONS_JSON`) granted `enrich-and-sync` to no consumer. With CTO
   approval it now grants it to `odoo-gl`, in rail test config only (no production or
   deploy file). If the action is refused again, E3 records **BLOCKED** with that reason.
2. **EIE contract.** Both rail tenants' graph targets (plasticos `Facility`,
   synthneutral `Station`) declare the two-writer row marker `line_provenance`. Only
   `converge` writes such a row; `enrich` and `enrich-and-sync` skip the graph leg by
   design (`GRAPH_WRITE_REQUIRES_CONVERGE`, `app/engines/handlers.py`
   `_enrich_graph_skip_reason`; `docs/contracts/data/graph_sync_intents.md`). If Gate
   routes the call, E3 asserts that documented path: a signed completed response, EIE's
   `graph_write_requires_converge` record for the entity, and no Facility in Neo4j.

The brief asked for a Neo4j readback of the synced fields after `enrich-and-sync`. EIE's
contract sends no such sync on either rail tenant, so E3 asserts the documented absence
instead (CTO-QUESTION IV-R1E). The positive graph write stays proven by the converge cases
(P07, P18).

## Runs

Full rail run `20261204T042812Z-ed25519` (`rail.py run --profile ed25519`: every case, the
new one included; key-leak check clean). Images: Gate `1b599af`, EIE `33b8e67d`, CEG
`90a4ba5c`, each at its repository's `main`.

- `IV-R1-E1`, `IV-R1-E2`, `IV-R1-E3`: PASS.
- Every existing case: PASS, except these unchanged environment verdicts:
  - P09 and P12: NOT_RUN (inconclusive in this environment).
  - P11-owner-collision: NOT_RUN (registration is static here).
  - F-A1-05: MITIGATED.
  - F-A1-11: WITNESSED.

An earlier run on day-old Gate and CEG images failed P05, P22, P23, P27, P30 and M2-FP-1..5a. All
of them pass once the images match the integrated heads.
