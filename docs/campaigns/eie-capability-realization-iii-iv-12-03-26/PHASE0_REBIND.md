# Phase 0 rebind (as of 2026-12-04, correction pass; first written 2026-12-03)

This is the baseline the pack was written against. **Gate G1 repeats every check here before any implementation.**
If a SHA has moved, G1 re-verifies each line anchor in §5 that sits in a file the move touched, and updates this file in
the same PR as the G1 record. Do not execute against stale anchors.

## 1. Repositories

| Repository | Ref | SHA | Notes |
|---|---|---|---|
| Quantum-L9/Enrichment.Inference.Engine (EIE) | `main` | `db2cf4bba9cb6f661f467c3ccf76b4fbb57b5f75` | Moved from `e44d2116` through #531 `7a172102`, #532 `6b1e4808`, #534 `39da58ab`, #500 `d89f2836`, #536 `6911eabc` and #537 `db2cf4bb`. The observed-association seams (`packet_router.py`, `observed_association_contract.py`, `observed_relationship_producer.py`, `gate_ingress.py`, `test_sweep_activation.py`, `test_gate_registration.py`, the e6 test) are byte-unchanged since `aea4e5b7`'s base; `main.py`, `handlers.py`, `orchestration_layer.py` and `config.py` moved (§5). |
| Quantum-L9/cognitive.engine.graphs (CEG) | `main` | `e1504b9c` | Moved from `13eb75c`, via #658: `engine/gates/compiler.py`, `engine/handlers.py` and `engine/config/settings.py`. G1 re-verifies the CEG anchors in §5. EIE's `tests/contracts/ceg_revision.py` still pins `1ebf9467`; CEG `main` is 3 commits ahead of the pin (#656-#658). |
| Quantum-L9/constellation.gate (Gate) | `main` | `142dec4` | — |
| IB-Odoo_19 (Odoo) | `Staging` | `eddd3fc` | The earlier pin `0b24cd9` is not in the shallow clone; G1 fetches enough history to confirm or drop it. |
| Quantum-L9/.github | `main` | `95015fcb` | Authority for the projection bundles below. |
| Gate_SDK in EIE's environment | tag `v1` | — | `pyproject.toml:104`. `packet.provenance.original_source_node` exists (`constellation_node_sdk/gate/policy.py:53`). |

The deterministic rail rerun `20261204T001317Z-ed25519` (2026-12-04) ran at EIE `6911eabc`, Gate `142dec4`, CEG
`e1504b9c`, and completes the Campaign IV re-proof IV-1 (ACCEPTANCE IV-21; [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md)).
#537 landed after it and only removes the unrouted simulation demo (I; not re-run).

## 2. Governing authority

- Planner mode was active with 7 projections `ADMITTED_AND_CURRENT` against `.github` `95015fcb`.
- Children bind `/coding-agent` (projection `l9.projection/coding-agent-execution@1`) before any change ([EXECUTION.md](EXECUTION.md) §3).
- Memory hydration was **refused** for every namespace (the principal is not authorized). No Plan record was read.
  This is a recorded gap, not evidence that no prior decision exists.

## 3. EIE PRs (rebound 2026-12-04, per OD-14 §5)

| PR | State | Head / merge | Relevance to this pack |
|---|---|---|---|
| #531 N14 domain-logic purge | **merged** | merge `7a172102` | Changed the deferred module `app/engines/inference/nary_inference_engine.py`. That conflicts with ACCEPTANCE IV-20 ("deferred modules are unchanged") as a baseline: IV-20 is now measured from `db2cf4bb`, and the #531 change is a finding for its owner, not reverted here. |
| #532 P1 multi-provider | **merged** | merge `6b1e4808` | Finding: `lanes/P1_MULTI_PROVIDER.md:70` says "default settings keep pre-P1 behaviour exactly"; after #532 settlement is `max(flat, tracker)`. Recorded for Campaign II's owner; not fixed in this pack. |
| #534 R2-RET (A-1, D-1, A-5, C-K2) | **merged** | head `32748311`, merge `39da58ab` (2026-12-03T23:46Z) | Its manifest overlap with W3 is moot: W3 builds on a `main` that contains it. |
| #500 DEEP-GUARD | **merged** | merge `d89f2836` | CI only. |
| #536 N16 M2 first proof rail | **merged** | merge `6911eabc` | Tests and docs. Carries lane N16 and its rail case `m2_first_proof` (OD-17): N16 has an artifact on `main`. |
| #537 simulation demo retirement | **merged** | merge `db2cf4bb` (2026-12-04T00:14Z) | Retired `app/services/simulation_bridge.py` and `tests/test_simulation_bridge.py`; touched `app/main.py`, `app/engines/handlers.py`, `app/engines/orchestration_layer.py`. W3 builds on it; no open-PR overlap remains. |
| #533 (superseded) | **closed** | — | OD-13. |
| #535 (this pack) | open | — | Sole successor. |
| #502 PR-FAST-COVERAGE | open | `dffc51ae` | `Repo.mk`, `tests/ci/*`; no overlap. |
| #488 SCAN-AUTH | open, `CodeQL` red | `948dbcc9` | `app/core/auth.py`; no overlap. |

No open PR shares a write path with W3 at `db2cf4bb`. G1(c) still re-probes against whatever is open then.

## 4. Ledger ids, checked against `main` `db2cf4bb`

- `docs/campaigns/eie-capability-realization-ii-12-03-26/DECISIONS.md` and `decisions.json` still end at **D13**.
- **`D14` is now cited on `main` with two meanings**, and has no ledger entry:
  - `lanes/P1_MULTI_PROVIDER.md:3` (merged #532): "enable all of them … add deepseek pro and flash";
  - `lanes/N14_DOMAIN_LOGIC_PURGE.md:6` (merged #531): "remove from EIE which should have no domain logic".
  - #534's body gave a third: "Realization II deltas admitted at D3 (operator decision D14)"; the same text is in the
    #534 commit message on `main`.
- **`D3`** in the ledger is Cursor-Governance #1325. The "D3 implementation admission" is a gate named inside D13, and no
  later ledger entry records it. `A-1`, `D-1`, `A-5` (proposed) and `C-K2` (deferred, P3) were implemented by merged
  #534.
- Resolution belongs to Campaign IV gate IV-G0 ([lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md)). It never blocks
  Campaign III work, which neither writes nor relies on those decisions. New ids start at `D15`. Nothing is backdated.

## 5. Line anchors G1 must re-verify

| Repo | Anchor | What it must still say |
|---|---|---|
| EIE | `app/engines/packet_router.py:1673-1698` | `RelationshipAssertion` fields as listed in IC-1. |
| EIE | `app/engines/packet_router.py:1850-1894`, :2980-2987 | Idempotency key `eie:relsync:{tenant}:{evidence_ref}:{sha16}`; the ack rule. |
| EIE | `app/engines/observed_association_contract.py:39-47`, :109-113, :231-311 | Grammar; fail-closed resolver. |
| EIE | `app/services/crm/observed_relationship_producer.py:82`, :87-126, :129-159, :210-373 | `PROVIDER`, status enum, refs, flow. |
| EIE | `app/main.py:225-249`, runtime-allowed set near :366-382 (moved by #537) | Sweep actions, advertised actions, runtime-allowed actions. |
| EIE | `app/engines/handlers.py:1954` (`get_handler_map`, moved); `app/engines/orchestration_layer.py` imports and `register_handler` calls from :49 (moved) | Registration. |
| EIE | `app/core/config.py:177`, :214 (moved) | `observed_association_send_enabled`; the sweep flag precedent `l9_enrichment_sweep_enabled`. |
| EIE | `app/middleware/gate_ingress.py:42-63`, :145-176 | Gate-only ingress. |
| EIE | `tests/unit/test_eie_native_e6_observed_association.py:474`, :491 | Import ban on the producer. |
| EIE | `tests/unit/test_sweep_activation.py:65`, :108-137, :402 | Action-set equalities. |
| EIE | `tests/services/test_gate_registration.py:106-132` | Advertised ⊂ allowed. |
| CEG | `engine/config/schema.py:1052-1077`; `engine/sync/generator.py:1002-1008`, :1082-1095, :1159-1235, :1328-1351 | Grammar; time fields; edge declaration; ref namespaces; uniqueness constraint. |
| CEG | `engine/handlers.py:2100-2155`, :5358-5366, :5404-5517 | Refusals; revision conflict; ack. |
| CEG | `tests/fixtures/design_packs/plasticos/spec.yaml` (edges `EXCLUDED_FROM`, `TRANSACTED_WITH` :274-293; domain description :24-26; :406-411; :506-515; :583-587) | The ontology edges exist; no endpoint, `observedfrom` or `refnamespace`; `community_match`. |
| CEG | `engine/gds/scheduler.py:735-797` (projection :775-779); `engine/scoring/assembler.py:674-725` | Louvain projection without tenant filter; `community_match` values (UP-9 (f)). |
| CEG | `tests/unit/test_tenant_mapping_identity.py:56-81`, :127-147 | Synthetic `observedfrom` fixture pattern. |
| Gate | `routing/hand_curated_owners.py:20-62`; `routing/action_ownership.py:35-134`; `resilience/replay_safety.py:28-92` | Owner map; classes; one attempt. |
| Gate | `config/settings.py:92-133`, :384-406; `boundary/ingress_validator.py:166-276`; `routing/dispatch.py:99-125` | Caller policy; ingress checks; Gate re-authoring. |
| Gate | `config/node_registry.yaml:23-31`; `node_registry.l9-runtime.yaml:35-43`; `tests/e2e/docker/node_registry.rail.yaml:20-27` | EIE `supported_actions`. |
| Gate | `tests/unit/test_node_registry_yaml_content_pinned.py:21-26`; `tests/architecture/test_seam_route_contract.py:95-98`; `tests/architecture/test_enrichment_sweep_route.py:119`, :138 | The two pinned registry digests; the exact-set tests W2 extends. |
| Odoo | `plasticos_gate/services/gate_client.py:44`, :48, :174-215, :312-333, :459-486 | Consumer and sync identities; the sweep template. |
| Odoo | `plasticos_gate/services/gate_sync.py:16-18`, :145-155, :192-199, :394-443 | Pack names; facility ref; payload. |
| Odoo | `plasticos_matching/models/match_exclusion.py:16-85` | Exclusion model (UP-1, rejected; kept as evidence). |
| Odoo | `plasticos_logistics/services/state_machine.py:9-20`; `plasticos_logistics/models/load.py:154-162`, :389-409, :938-952, :1089, :1117-1154 | Load lifecycle, endpoints, company, deletion guard (UP-9). |
| Odoo | `plasticos_transaction/models/transaction.py:106-121`, :1118-1119, :1259-1272, :1391-1447, :1756, :1763; `transaction_bulk_update_wizard.py:16-26`, :74-94 | Why per-transaction fails (OPERATOR_DECISIONS §D.1). |
| Odoo | `plasticos_matching/models/graph_sync_outbox.py:10-14`, :43-47, :90-143, :236-294 | Outbox modes, states and superuser use. |
| Odoo | `plasticos_security_base/security/record_rules.xml:7-24`; `plasticos_security_base/models/res_partner.py:18` | Private-partner rule; `is_private`. |
