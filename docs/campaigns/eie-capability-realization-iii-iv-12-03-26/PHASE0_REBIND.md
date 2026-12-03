# Phase 0 rebind (as of 2026-12-03, planning session)

This is the baseline the pack was written against. **Gate G1 repeats every check here before any implementation.**
If a SHA has moved, G1 re-verifies each line anchor in §5 that sits in a file the move touched, and updates this file in
the same PR as the G1 record. Do not execute against stale anchors.

## 1. Repositories

| Repository | Ref | SHA | Notes |
|---|---|---|---|
| Quantum-L9/Enrichment.Inference.Engine (EIE) | `main` | `e44d21169d830241ab2191479a9d1af296982778` | The observed-association seams are unchanged since `1a639d17`. |
| Quantum-L9/cognitive.engine.graphs (CEG) | `main` | `13eb75c` | The relationship, observed-association and scoring paths are unchanged since `84bd422`. |
| Quantum-L9/constellation.gate (Gate) | `main` | `142dec4` | — |
| IB-Odoo_19 (Odoo) | `Staging` | `eddd3fc` | The earlier pin `0b24cd9` is not in the shallow clone; G1 fetches enough history to confirm or drop it. |
| Quantum-L9/.github | `main` | `95015fcb` | Authority for the projection bundles below. |
| Gate_SDK in EIE's environment | tag `v1` | — | `pyproject.toml:104`. `packet.provenance.original_source_node` exists (`constellation_node_sdk/gate/policy.py:53`). |

## 2. Governing authority

- Planner mode was active with 7 projections `ADMITTED_AND_CURRENT` against `.github` `95015fcb`.
- Children bind `/coding-agent` (projection `l9.projection/coding-agent-execution@1`) before any change ([EXECUTION.md](EXECUTION.md) §3).
- Memory hydration was **refused** for every namespace (the principal is not authorized). No Plan record was read.
  This is a recorded gap, not evidence that no prior decision exists.

## 3. Open EIE PRs (rebind required at G1, per OD-14 §5)

| PR | Head | Base | State at planning | Files (count; the ones that matter here) |
|---|---|---|---|---|
| #534 R2-RET (A-1, D-1, A-5, C-K2) | `30dee2767` | **the #531 branch** `agent/eie/n14-domain-logic-purge` | mergeable=false, **dirty**; CI 20 pass, 6 skipped, 1 cancelled (`pr / body`) | 17: `AGENTS.md`, `TODO.md`, `tools/l9_enrichment_manifest.yaml` (lines 30 and 35), `tests/compliance/test_module_reachability.py`, `app/services/chassis_handlers.py`, `app/services/graph_return_channel.py`, `app/api/v1/converge.py`, `docs/contracts/data/graph_return_intake.md`; deletes `app/agents/data_hygiene.py`, `app/models/events.py`, `app/services/outcome_delegator.py` and its test. |
| #532 P1 multi-provider | `6dd44f12e` | `main` | clean; no failures | 69: `.env.example`, `.pre-commit-config.yaml`, `TODO.md`, `app/core/config.py` (hunks near 25, 87, 270), `workflow_state.md`, engine and provider modules; removes the waterfall, consensus and LLM adapters. |
| #531 N14 domain-logic purge | `0dabc13de` (moved from `182e358`) | `main` | blocked; `Test Suite` in progress | 24: `.pre-commit-config.yaml`, `AGENTS.md`, `TODO.md`, `test_module_reachability.py`, `docs/ARCHITECTURE.md`, `kb/*`, inference, score and prompt files; modifies `nary_inference_engine.py` and restores `simulation_bridge.py` to `main`'s bytes. |
| #502 PR-FAST-COVERAGE | `dffc51ae0` | `main` | clean | `Repo.mk`, `tests/ci/*`. |
| #500 DEEP-GUARD | `1b4d04345` | `main` | blocked; `CI Gate` and `Test Suite` **failed** | CI workflow, `tools/changed_integration.py`. |
| #488 SCAN-AUTH | `67baca6c7` | `main` | blocked; `CodeQL` **failed** | `app/core/auth.py`, tests, `CHANGELOG.md`. |
| #533 (superseded) | `f3ce61c` | `main` | to be closed (OD-13) | — |

**#534 is stale against its base.** It merged an older #531 tip (`e0e85fa8c`) and has neither `182e35887` nor
`0dabc13de`. The heads differ on `app/services/simulation_bridge.py`, `tests/test_simulation_bridge.py` and
`tests/unit/test_n14_generic_engine.py`. This belongs to Campaign IV ([lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md)
IV-R1).

## 4. Ledger ids cited by open PRs, checked against `main`

- `docs/campaigns/eie-capability-realization-ii-12-03-26/DECISIONS.md` and `decisions.json` end at **D13**.
- **`D14` is not on `main`.** Three open PRs give it three meanings:
  - #532 (`lanes/P1_MULTI_PROVIDER.md:3`): "enable all of them … add deepseek pro and flash".
  - #531 (`AGENTS.md:433`, `N14_DOMAIN_LOGIC_PURGE.md:6`): "remove from EIE which should have no domain logic".
  - #534 (PR body): "Realization II deltas admitted at D3 (operator decision D14)".
- **`D3`** in the ledger is Cursor-Governance #1325. The "D3 implementation admission" that #534 relies on is a gate
  named inside D13. D13 says that admission "comes back to the operator for separate execution authorization", and no
  later ledger entry records it.
- `A-1`, `D-1` and `A-5` are lane delta ids with status **proposed** on `main` (`OVERLAP.md`). `C-K2` is **deferred, P3**
  on `main` (`BC_OVERLAP.md:25`), yet #534 implements it.
- Resolution belongs to Campaign IV gate IV-G0 ([lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md)). It never blocks
  Campaign III work, which neither writes nor relies on those decisions.

## 5. Line anchors G1 must re-verify

| Repo | Anchor | What it must still say |
|---|---|---|
| EIE | `app/engines/packet_router.py:1673-1698` | `RelationshipAssertion` fields as listed in IC-1. |
| EIE | `app/engines/packet_router.py:1850-1894`, :2980-2987 | Idempotency key `eie:relsync:{tenant}:{evidence_ref}:{sha16}`; the ack rule. |
| EIE | `app/engines/observed_association_contract.py:39-47`, :109-113, :231-311 | Grammar; fail-closed resolver. |
| EIE | `app/services/crm/observed_relationship_producer.py:82`, :87-126, :129-159, :210-373 | `PROVIDER`, status enum, refs, flow. |
| EIE | `app/main.py:225-249`, :370-382 | Sweep actions, advertised actions, runtime-allowed actions. |
| EIE | `app/engines/handlers.py:2020-2034`; `app/engines/orchestration_layer.py:26-30`, :55-69 | Registration. |
| EIE | `app/core/config.py:135-141`, :174-182 | `observed_association_send_enabled`; the sweep flag precedent. |
| EIE | `app/middleware/gate_ingress.py:42-63`, :145-176 | Gate-only ingress. |
| EIE | `tests/unit/test_eie_native_e6_observed_association.py:474`, :491 | Import ban on the producer. |
| EIE | `tests/unit/test_sweep_activation.py:65`, :108-137, :402 | Action-set equalities. |
| EIE | `tests/services/test_gate_registration.py:106-132` | Advertised ⊂ allowed. |
| CEG | `engine/config/schema.py:1052-1077`; `engine/sync/generator.py:1002-1008`, :1082-1095, :1159-1235, :1328-1351 | Grammar; time fields; edge declaration; ref namespaces; uniqueness constraint. |
| CEG | `engine/handlers.py:2100-2155`, :5358-5366, :5404-5517 | Refusals; revision conflict; ack. |
| CEG | `tests/fixtures/design_packs/plasticos/spec.yaml` (edges `EXCLUDED_FROM`, `TRANSACTED_WITH`; :406-411; :583-587) | The ontology edges exist; no endpoint, `observedfrom` or `refnamespace`. |
| CEG | `tests/unit/test_tenant_mapping_identity.py:56-81`, :127-147 | Synthetic `observedfrom` fixture pattern. |
| Gate | `routing/hand_curated_owners.py:20-62`; `routing/action_ownership.py:35-134`; `resilience/replay_safety.py:28-92` | Owner map; classes; one attempt. |
| Gate | `config/settings.py:92-133`, :384-406; `boundary/ingress_validator.py:166-276`; `routing/dispatch.py:99-125` | Caller policy; ingress checks; Gate re-authoring. |
| Gate | `config/node_registry.yaml:23-31`; `node_registry.l9-runtime.yaml:35-43`; `tests/e2e/docker/node_registry.rail.yaml:20-27` | EIE `supported_actions`. |
| Odoo | `plasticos_gate/services/gate_client.py:44`, :48, :174-215, :312-333, :459-486 | Consumer and sync identities; the sweep template. |
| Odoo | `plasticos_gate/services/gate_sync.py:16-18`, :145-155, :192-199, :394-443 | Pack names; facility ref; payload. |
| Odoo | `plasticos_matching/models/match_exclusion.py:16-85` | Exclusion model. |
| Odoo | `plasticos_matching/models/graph_sync_outbox.py:10-14`, :43-47, :90-143, :236-294 | Outbox modes, states and superuser use. |
| Odoo | `plasticos_security_base/security/record_rules.xml:7-24`; `plasticos_security_base/models/res_partner.py:18` | Private-partner rule; `is_private`. |
