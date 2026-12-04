# W2: Gate action `observed-association-ingest` (Constellation.Gate)

Brief-Kind: builder. Contract id: `cr3-w2-gate-action`. Repository: `Quantum-L9/constellation.gate`, base `main` at the
G1 SHA. Branch: `agent/gate/w2-observed-association-ingest`.

**Do not start before G0 and G2-GATE** (EXECUTION §1a). UP-3 is resolved by OD-3; no G0 question is needed for it.

Paths below: `cg/` is `constellation-gate/src/constellation_gate/` and `T/` is `constellation-gate/tests/`.

## OBJECTIVE
Register one consumer action, owned by EIE, by following the enrichment-sweep precedent
(`docs/contracts/enrichment-sweep-route.md`) exactly. Gate stays payload-opaque. Add no routing code, change no ADR,
and do not touch the `sync` seam.

## WRITE PATHS AND EDITS
| File | Edit |
|---|---|
| `cg/routing/hand_curated_owners.py` (map at :20-62) | Add `"observed-association-ingest": "eie"`. |
| `cg/routing/action_ownership.py` | Add the action to the `CONSUMER_ACTIONS` tuple (:79-82) and extend its comment (:67-78). **Not** to `SEAM_ACTIONS`, `OPERATOR_ONLY_ACTIONS` or `WORKER_ORIGINATED_OPERATOR_ACTIONS`. |
| `cg/resilience/replay_safety.py` | Add it to `WORKER_OWNED_RETRY_ACTIONS`, next to the sweep entries at :54-61, with a comment: retry belongs to Odoo's outbox, and CEG `evidence_ref` replay makes a resend safe. `GATE_REPLAY_SAFE_ACTIONS` stays empty. |
| `cg/config/node_registry.yaml` (:23-31), `cg/config/node_registry.l9-runtime.yaml` (:35-43), `T/e2e/docker/node_registry.rail.yaml` (:20-27) | Add it to `enrichment-engine.supported_actions`. |
| `T/architecture/test_seam_route_contract.py` (:46) | Extend `EIE_CONSUMER_INBOUND`. The equalities at :95-98 must hold. |
| `T/architecture/test_enrichment_sweep_route.py` (:119, :138) | Extend the exact action sets to include the new action; no other edit. |
| `T/unit/test_node_registry_yaml_content_pinned.py` (:21-26) | Update the **two pinned YAML digests** to the new registry bytes, nothing else. |
| `T/architecture/test_observed_association_ingest_route.py` (new) | Mirror `T/architecture/test_enrichment_sweep_route.py`: ownership and resolution (:118-160); not operator, not seam (:167-180); consumer admitted, refused, and unable to present a node identity (:189-220); worker default rule (:225); one attempt (:264). Add: the sync identity `odoo-plasticos-sync` is refused this action. |
| `docs/contracts/observed-association-ingest-route.md` (new) | Owner, class, caller policy, the payload-opacity statement, the idempotency requirement (`L9_REQUIRE_IDEMPOTENCY_FOR_ACTIONS`), and the provenance Gate attests to EIE (`original_source_node`, re-signed child). State that Gate does not bind payload fields to the tenant: EIE must, and does. |
| `constellation-gate/.env.example` (:137, :151) | Example only: add the action to the `odoo-plasticos-v1` consumer actions. **Never** to `odoo-plasticos-sync-v1`. |
| `CHANGELOG.md` | One entry. |

`cg/config/node_actions/` needs no manifest: the action is hand-curated. No ADR amendment is required:
`ADR-action-ownership.md` needs amending only for worker allowances on operator-only actions.

## ACCEPTANCE
GT01-GT06 and RL-09 (rail registry) from [../ACCEPTANCE.md](../ACCEPTANCE.md). Also P03: write the full owner census,
including manifest-derived actions, into the PR body.

These must pass unedited: `T/support/action_partition.py`; `T/architecture/test_action_ownership_fail_closed.py:271-287`;
`T/resilience/test_replay_safety.py` (it is parametrized, so it picks up the action); the whole Gate suite through the
repository's own make targets (verify the names at G1).

**Ordering (GATE-OWN-01).** Gate refuses **all** of EIE's registration if EIE advertises an action Gate does not own.
W3's flag therefore stays off in every environment until this registration is live there; the rail (W5-S) runs this
unit's head.

## STOP AND ASK
- Any change to `ingress_validator.py`, `dispatch.py`, the settings model, or the sync seam.
- Any test that would need weakening.

## PUBLISH
Use the [EXECUTION.md](../EXECUTION.md) §4 publication steps. Report `CTO-STATUS: ready-to-merge <pr> <head sha>`.
