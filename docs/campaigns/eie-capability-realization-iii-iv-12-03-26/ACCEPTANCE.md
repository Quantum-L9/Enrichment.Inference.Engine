# Acceptance: every proof, its owner, and what it does not prove

Every row starts `NOT_RUN`. A row closes as PASS only with all of the following:
- the exact repository revision it ran at;
- the fixture;
- the expected and observed outcomes;
- a run receipt (command plus output, or CI run URL);
- one sentence saying what the row does **not** prove.

A row that cannot run is BLOCKED, naming the [BLOCKERS.md](BLOCKERS.md) id. It is never skipped or weakened
(`95-test-fix-policy`). Commands are the target repository's own targets, verified at G1. They are not preauthorized
shell commands.

A synthetic pass proves the machinery only. Production activation needs separate authorization and is not part of this
campaign (OD-12).

## P. Gates and census (CTO)

| Id | Proof | Unit |
|---|---|---|
| P00 | Every SHA in PHASE0_REBIND §1 is re-fetched and every §5 anchor re-verified. Deployed revisions are listed separately as UNKNOWN unless evidenced. | G1 |
| P01 | The Odoo, HubSpot and Salesforce CRM registry entries are listed, showing which are runtime-reachable and which only importable (`app/services/crm/__init__.py:37-39`). The list is unchanged after W3. | G1, W3 |
| P02 | `OdooClient` is reachable only from the disabled writeback path; no ingress module imports it. | W3 |
| P03 | The full Gate action-owner census, including manifest-derived actions, shows `observed-association-ingest` is new and unowned before W2. | G1, W2 |
| P04 | The fixture is the closed-load facility pair (`plasticos.load` → existing `TRANSACTED_WITH`, UP-9), admitted at G3 after the CEG CTO answers P-11 and P-12. The rejected exclusion fixture (OD-15) appears nowhere in W1-W5 code or fixtures. | G3 |
| P05 | The route is fixed (OD-2). Route A is documented and not built (ARCHITECTURE §6). | — |
| P06 | The G1(c) `merge-tree` result for each shared file against the live head of every then-open EIE PR is recorded, with the stacking decision. (At `db2cf4bb`, #531, #532, #534 and #537 are merged and no open PR shares a W3 path.) | G1 |

## O. Odoo publisher (W1)

| Id | Proof |
|---|---|
| O01 | Odoo is the first provider. Zero HubSpot or Salesforce calls are made, and no credentials are needed. |
| O02 | All three EIE CRM registry keys still work; the HubSpot and Salesforce synthetic suites pass unchanged (W3 runs them). |
| O03 | `tests/test_gate_single_egress.py` still passes: the only SDK egress site is `gate_client.py`. No Odoo→EIE or Odoo→CEG HTTP exists. |
| O04 | Identity separation: the new send uses the consumer identity `odoo`. The sync identity cannot send it, and the consumer still cannot send `sync`. |
| O05 | The request built for the fixture equals the golden request byte-for-byte (key order and formatting per CONTRACTS §2), and its checksum matches SHA256SUMS. |
| O06 | Record identity is per database and model. Two records with equal ids in different models never share a `source_ref` or idempotency header. |
| O07 | Only closed loads publish. A pair with no load in state `closed`, or whose endpoint does not resolve to exactly one facility (`is_facility`; the partner itself, else its single site child), publishes nothing and records the reason. No pair is derived from anything else. |
| O11 | Pair identity: two closed loads for the same facility pair give one outbox row and byte-identical requests (`source_record_id` = the first closed load published for the pair, stored in the outbox row). A third load closing later re-sends the same request. |
| O13 | Out-of-order close: a load with a **lower** id than the stored `source_record_id` closes later. The re-sent request is byte-identical and CEG reports `replayed`, not the refusal "evidence_ref is already recorded with different endpoints or evidence" (CEG `engine/sync/generator.py:1133`, `engine/handlers.py:5377-5386`). |
| O12 | Terminal state only: a load in `delivered`, `exception` or any earlier state publishes nothing, including after `exception` → `draft`. Only the transition to `closed` enqueues. |
| O08 | Publishing writes nothing to `res.partner`, `crm.lead` or company records, and changes no schema outside the new outbox. |
| O09 | The existing `converge`, `match`, `sync` and sweep suites pass unchanged (W1 §Regression). |
| O10 | No new XML-RPC credential, Gate client or direct socket is added. |

## I. Isolation (W1, OD-6)

| Id | Proof |
|---|---|
| I01 | A load whose company is not the configured company, or whose endpoints belong to another company, is not published. |
| I02 | A pair whose endpoint, or the endpoint's commercial partner, is `is_private = True` (where `plasticos_security_base` is installed) is not published, even though the cron runs with elevated rights. |
| I03 | Without `plasticos_security_base` installed, the guard `"is_private" in Partner._fields` holds and the publisher still runs. |
| I04 | An empty company allow-list publishes nothing (fail closed). |
| I05 | Running as superuser does not widen the set: the result equals the explicit domain's result. |

## GT. Gate (W2)

| Id | Proof |
|---|---|
| GT01 | The action resolves to owner `eie`, class `CONSUMER_ACTIONS`, not seam and not operator-only. The partition test (`tests/support/action_partition.py`) passes. |
| GT02 | The consumer key `odoo` with the action is admitted. The sync key `odoo-plasticos-sync` is refused for it. A key without the action is refused. |
| GT03 | A consumer cannot claim a registered node identity or `origin_kind=gate`. A caller-supplied `original_source_node` that differs from the signer is refused. |
| GT04 | One attempt is made and the action is in `WORKER_OWNED_RETRY_ACTIONS`. `GATE_REPLAY_SAFE_ACTIONS` stays empty. |
| GT05 | A tenant outside the policy's tenants is refused. |
| GT06 | `EIE_CONSUMER_INBOUND == CONSUMER_ACTIONS`, and the static-registry equality holds (`test_seam_route_contract.py:95-98`). |

## E. EIE adapter and core (W3)

| Id | Proof |
|---|---|
| E01 | HubSpot is byte-identical: `test_replay_reproduces_the_evidence_ref_and_gate_key` and `test_evidence_ref_separates_tenant_direction_type_and_identity_but_not_labels` pass **unedited**. The whole producer suite passes unedited: moved symbols stay importable from the producer through re-export. |
| E02 | The e6 import ban (`test_eie_native_e6_observed_association.py:474`, :491) passes unedited. The new handler and core never load the producer. |
| E03 | With the flag off, the action is neither advertised nor registered, and a direct call returns `DISABLED`. Clarification (2026-12-04, from the independent audit of #542): "registered" here means *registered with Gate*, i.e. advertised in the Gate registration. Following the sweep precedent, the SDK handler is registered with the node unconditionally (`app/engines/orchestration_layer.py:58`) and refuses with `DISABLED` while the flag is off. With the flag on but `observed_association_send_enabled` off, the call also returns `DISABLED`. |
| E04 | Provider binding (OD-8): an attested `odoo` with provider `odoo` is admitted. An attested other node, missing provenance, an empty source map, or a provider not in the map each return `PROVIDER_NOT_BOUND`, with **zero** mapping resolutions and **zero** sends (counted on a spy). |
| E05 | Malformed input each returns `INVALID_INPUT` with zero sends: an unknown key at any level; a tenant-shaped key; a time key; a list instead of an object; a bool or zero record id; a dotted field name; a category over 64 characters; `from` equal to `to`; the wrong `contract`. |
| E06 | The tenant comes only from the packet: a payload with the same structure under another tenant cannot select another tenant's mapping. |
| E07 | An unresolvable or ambiguous mapping returns `CONTRACT_NOT_DECLARED` before any send. |
| E08 | Outcome mapping: transport failure gives `retryable/TRANSPORT_UNAVAILABLE`; a 4xx, failure packet or unconfirming ack gives `retryable/NOT_ACKNOWLEDGED`; CEG `ObservedAssociationRejectedError` gives `refused/MAPPING_REJECTED_BY_CEG`. Only a full ack plus `MAPPING_VERIFIED_BY_CEG` gives `synced`. |
| E09 | No `source_revision`, `observed_at` or `expires_at` is set on the row in v1 (UP-5). `expires_at` would be honoured by CEG scoring only, never gates or GDS, and is not a withdrawal path (BLOCKERS P-7). |
| E10 | Neutrality: the new modules contain none of `exclusion`, `facility`, `supplier`, `buyer`, `plasticos` or `partner`. The core also contains neither `odoo` nor `hubspot` (asserted on source text, like the producer test at :909). |
| E11 | The registration set tests (`test_sweep_activation.py`, `test_gate_registration.py`, `test_enrichment_sweep.py:652-662`, `tests/compliance/test_architecture.py:92`; anchors re-verified at G1) are extended to name the new action without weakening any equality. (`tests/test_simulation_bridge.py` was deleted by #537.) |
| E12 | The golden request and result fixtures are byte-identical to the pack's ([SHA256SUMS](SHA256SUMS)). The adapter translates the golden request to exactly `(odoo, res_partner, res_partner, PLASTICOS_LOAD, 1)` and source ref `odoo:plasticos.load/42#pickup_partner_id->delivery_partner_id`. The graph ids stay `res.partner:101` and `res.partner:202`. |

## C. CEG (W4)

| Id | Proof |
|---|---|
| C01 | A synthetic tenant declaring an `observedfrom` key of the Odoo shape on a DIRECTED Facility→Facility sync-managed edge, with `refnamespace: res.partner`, accepts one row: `created_count == 1`. |
| C02 | Replaying the same row gives `replayed_count == 1` and one edge (Cypher count). |
| C03 | An undeclared key raises `ObservedAssociationRejectedError` (HTTP 422) and writes nothing. |
| C04 | A missing endpoint node is refused and writes nothing. |
| C05 | A bare id or an id outside the namespace is refused (`_ref_defect`). |
| C06 | The same row under tenant B does not touch tenant A's graph. |
| C07 | (W4-M, after G3) The plasticos pack with the G3 declaration loads. Existing plasticos tests pass. The `res.partner:<id>` Facility ids written by the Odoo sync shape satisfy the namespace. |

## RL. Rail, end to end (W5; OD-11 steps 6 and 7)

The rail uses a real signed Gate, real EIE, real CEG and Neo4j Enterprise from the test image. The Odoo side is a test
consumer client that signs as node `odoo` with the consumer policy and sends the golden request. Facility endpoint nodes
are created first through the existing `sync` action, using the Odoo row shape.

| Id | Proof |
|---|---|
| RL-01 | Positive: the result is `synced` with `MAPPING_VERIFIED_BY_CEG`, **and** a Cypher read shows exactly one edge of the tenant's declared type from `res.partner:101` to `res.partner:202`. The edge has the returned `evidence_ref`, `assertion_status=observed`, `polarity=positive` and the correct `_tenant`. The HTTP status alone is not asserted as proof. |
| RL-02 | Cached redelivery: the same request sent again immediately, with the same idempotency header, returns the original acknowledgment unchanged (`created=true` and `replayed=false` is correct — Gate may answer from its keyed cache and never reach CEG), the same `evidence_ref`, and still one edge. |
| RL-02b | Durable CEG replay: after the Gate cache is cleared (process restart), the same request is `synced`, CEG reports `replayed_count == 1` and `created_count == 0`, the same `evidence_ref`, and still one edge. |
| RL-03 | Provider impersonation: a different consumer key (`odoo-gl` or a test node), admitted for the action at Gate, sending `provider: odoo`, gives `PROVIDER_NOT_BOUND`. The Cypher edge count is unchanged. |
| RL-04 | Cross-tenant: the `odoo` key sending for a tenant outside its policy is refused at Gate. EIE and CEG record nothing. |
| RL-05 | Mapping drift: CEG's spec lacks the key that EIE's mirror declares. Result `refused/MAPPING_REJECTED_BY_CEG`; no edge. |
| RL-06 | Missing endpoint: `to` names a partner with no node. Result refused or `NOT_ACKNOWLEDGED`, never `synced`; no edge. |
| RL-07 | Malformed input reaching EIE through Gate gives `INVALID_INPUT`; CEG receives no `sync` (Gate log or CEG audit). |
| RL-08 | Unauthorized writeback: the run issues no `writeback` action, and a direct `writeback` attempt is refused (the handler is disabled). |
| RL-09 | The sync key `odoo-plasticos-sync` cannot call the action through Gate. |
| RL-10 | Existing rail suites (`tests/integration/test_observed_relationship_producer.py`, `test_l5_guard_seam.py`) still pass on the same rail. |

## R. Observed-relationship integrity

| Id | Proof |
|---|---|
| R01 | Exactly one `observedfrom` and both namespaces resolve from the tenant spec. No caller chooses a relation label. |
| R02 | No mapping, or an ambiguous or reversed one, is refused before any network call. |
| R03 | `evidence_ref` and `source_ref` are deterministic and scoped by tenant and provider. |
| R04 | = RL-02. |
| R05 | Two tenants with identical Odoo record ids stay isolated (= C06 plus RL-04). |
| R06 | A missing endpoint, negative ack, malformed ack or failure packet is never reported as `SYNCED` (E08, RL-06). |
| R07 | Gate timeout, Gate 4xx and binding failure stay distinct outcomes. An unknown commit stays `retryable`, never `synced`. |
| R08 | A mirror-only resolution is never reported as CEG-verified (E08). |
| R09 | `confidence=1.0` means association membership only. No interest, readiness or suitability is implied; this is a documentation assertion in the W3 contract doc. |
| R10 | Lifecycle: no withdrawal path exists in v1. The W1 ADR and the W3 contract doc say so and cite OD-16; production stays blocked on BLOCKERS P-7. No development unit claims withdrawal. |
| R11 | Consumer witness: after RL-01, a graph read finds the edge. (W5-P only, after G3) after CEG's Louvain job runs on the rail, the two endpoint facilities' `community_id` values are read back and recorded, against a baseline run before the edge existed. |
| R12 | Tenant isolation of `community_id` (BLOCKERS P-11): two tenants in one database, each with its own `TRANSACTED_WITH` edges; after Louvain, tenant A's `community_id` values are unaffected by tenant B's edges. Observed, not assumed. Until the CEG CTO answers P-11 this row is expected BLOCKED, never PASS by argument. |
| R13 | Community score delta (BLOCKERS P-12): `community_match` for a facility with no `TRANSACTED_WITH` edge is measured before and after Louvain runs with one published edge elsewhere in the tenant. The observed values are recorded at G3; no expected number is asserted in advance. |
| R14 | Pair identity end to end: two closed loads for the same pair produce one edge and one `evidence_ref`; the second delivery is `replayed`. |

## X. Deferral and regression

| Id | Proof |
|---|---|
| X01 | No n-ary inference path, flag default, API, schema or new test is added (diff check over `app/engines/inference/nary_inference_engine.py` and its tests). |
| X02 | The same for hierarchical synthesis (`app/engines/convergence/hierarchical_synthesis.py`). |
| X03 | HubSpot and Salesforce behaviour is preserved, with no live account (= E01, O02). |
| X04 | Realization I and operational-acceptance evidence stays valid, or is re-qualified where a shared file changed. |
| X05 | Campaign II PRs are not overwritten: G1(c) is recorded, and nothing is rebased or force-pushed. |
| X06 | No paid call and no production CRM mutation occurs. |

## IV. Campaign IV (see [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md))

| Id | Proof |
|---|---|
| IV-01 | The 35-row partition is exact (AUDIT §3), with no duplicated implementation scope. |
| IV-02 | The current authority, or an explicit block, is recorded. |
| IV-03 | The live PR overlap and shared-symbol matrix is recorded (IV-R1 … IV-R4). |
| IV-04 | Gate-only ingress, and caller-identity rejection. |
| IV-05 | Cross-tenant denial. |
| IV-06 | No unauthorized provider call or spend. |
| IV-07 | Convergence admits fields with provenance. |
| IV-08 | Graph feedback cannot launch research on its own. |
| IV-09 | Graph retry covers only unacknowledged intent. |
| IV-10 | Batch partial failure and bounds. |
| IV-11 | Discovery pagination and source identity. |
| IV-12 | A draft, rejected or stale spec cannot publish. |
| IV-13 | An event sink failure is reported truthfully. |
| IV-14 | Audit persistence survives crash and replay, and retention holds. |
| IV-15 | No duplicate journal or graph writer exists. |
| IV-16 | Scoring ownership is clear and relevance is approved. |
| IV-17 | Lead routing and handoff make no autonomous mutation. |
| IV-18 | Domain-specific rules stay with their owner. |
| IV-19 | Legacy public callers stay compatible. |
| IV-20 | Deferred modules are unchanged from `db2cf4bb`. (Merged #531 changed `nary_inference_engine.py`: AUDIT F-23, a finding for its owner.) |
| IV-21 | Combined regression and independent review. **Re-proof for rows 2, 6, 7 and 10 (IV-1): PASS**, deterministic rail run `20261204T001317Z-ed25519` (2026-12-04; ed25519; Gate_SDK 1.3.4; `L9_ENRICHMENT_PROVIDER=deterministic`; no provider keys, no paid calls) at EIE `6911eabc`, Gate `142dec4`, CEG `e1504b9c`: P05, P07, P14, P18, P22, P23, P27, P30 PASS with Neo4j graph readback. It is the first rail run on a post-#531/#532/#534 image. #537 (`db2cf4bb`) landed after it and only removes the unrouted `handle_simulate` / simulation bridge, so the converge paths the run proved are unchanged by it (I, inferred from the diff; not re-run). EIE's `tests/contracts/ceg_revision.py` pin is still `1ebf9467`. Rows 5, 14, 15 stay valid on their own receipts. **Scope (OD-27):** "The eight-probe deterministic rail is accepted as evidence for exactly the revisions and behaviors it tested, not as proof of the new adapter." The adapter's proof is W5-S. |
| IV-22 | Every row is disposed of or explicitly blocked. |

## Measures (recorded at G4; no uplift is forecast)

- Minimum: at least 1 Odoo closed-load facility pair accepted through Gate and persisted as the declared, directed CEG
  edge with a full ack and a graph read.
- Zero tolerances, each a count that must be 0:
  - direct EIE or CEG calls;
  - unauthorized CRM mutations;
  - cross-tenant leaks;
  - false `synced` results on negative cases;
  - extra edges on replay.
- Also counted:
  - candidate associations enumerated in the fixture, and how many were eligible versus refused, with reasons;
  - Gate admits versus denials;
  - ack rate;
  - latency and call count per association;
  - provider or network cost, which must be zero.
