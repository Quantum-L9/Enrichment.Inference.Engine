# W5: end-to-end rail proof, Odoo consumer → Gate → EIE → Gate `sync` → CEG (EIE repository)

Brief-Kind: builder, with an **independent auditor** who reruns it. Contract id: `cr3-w5-rail`. Repository: EIE.
Branch: `agent/eie/w5-odoo-ingress-rail`.

**Start once W2, W3 and W4-S have open PR heads.** No merge is needed: check the heads out as siblings and point the
harness at them.

## OBJECTIVE
Prove OD-11 steps 6 and 7 with a real signed Gate, real EIE, real CEG and Neo4j Enterprise. Success is a **graph read**,
not an HTTP status. This proof covers the Odoo-to-CEG route end to end; W1's Odoo code is proven separately in Odoo's
own suite, and the two halves share the byte-identical golden request.

## WRITE PATHS
- `tests/integration/test_observed_association_ingest_rail.py` (new, `pytestmark = pytest.mark.integration`).
- Helpers under `tests/integration/`, following `tests/integration/test_observed_relationship_producer.py`.

## HARNESS
Reuse the existing seam harness. Do not invent a new one:
- env: `L9_SEAM_GATE_ROOT`, `L9_SEAM_CEG_ROOT`, `L9_SEAM_NEO4J_URI` and `L9_SEAM_NEO4J_PASSWORD`, `L9_SEAM_GATE_PYTHON`, `L9_SEAM_BASE_PORT`;
- `EIE_REQUIRE_INTEGRATION=1`, which turns skips into failures;
- `make test-deep`.

**Rail configuration (test only).**
- Gate:
  - consumer key `odoo` (kind consumer) with `observed-association-ingest` in its actions, and the rail tenants;
  - a second consumer key (`odoo-gl`, or a test node) also admitted for the action, used for RL-03;
  - the sync key `odoo-plasticos-sync` without the action.
- EIE:
  - `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED=true`;
  - `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON={"odoo":["odoo"]}`;
  - `observed_association_send_enabled=true`.
- CEG and EIE use one tenant spec: the W4-S synthetic spec, with EIE's mirror the same bytes.

**Setup.** Create the two Facility endpoint nodes through the existing `sync` action, sending the Odoo `sync` row shape
with ids `res.partner:101` and `res.partner:202`. Endpoints must exist beforehand (OD-9).

## CASES
RL-01 … RL-10 from [../ACCEPTANCE.md](../ACCEPTANCE.md), each with a Cypher assertion on edge count and properties
where the row names one. Send the golden request from `tests/fixtures/observed_association_ingest/` unchanged for
RL-01, RL-02 and RL-03.

## W5-P: plasticos mapping (after W3-M and W4-M)
Repeat RL-01, RL-02 and RL-05 with the plasticos pack and mirror at the W4-M and W3-M heads.

R11 consumer witness: run CEG `match` for the supplier once before and once after the edge exists. The excluded buyer
must disappear only after. Record the two results. If the plasticos match path cannot run on the rail, mark R11 BLOCKED
with the reason; do not substitute another proof.

## ACCEPTANCE
RL-01 … RL-10, R04, R05, R07 and R11 (W5-P). Also record the measures (ACCEPTANCE §Measures).

## PUBLISH
Use the [EXECUTION.md](../EXECUTION.md) §4 publication steps. The auditor reruns the suite independently and reports
PASS or FAIL at the same head.
