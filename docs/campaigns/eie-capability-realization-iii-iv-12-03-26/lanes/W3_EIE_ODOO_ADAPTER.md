# W3: EIE reusable Odoo CRM ingress adapter; first capability: observed associations

Brief-Kind: builder. Contract id: `cr3-w3-eie-odoo-ingress`. Repository: `Quantum-L9/Enrichment.Inference.Engine`,
base `main` at the G1 SHA (`db2cf4bb` or later; #531, #532, #534 and #537 are merged into it). Branch:
`agent/eie/w3-odoo-ingress-adapter`. If G1(c) finds a textual conflict with a then-open PR, stack on that PR's exact
head with `PR_STACK=auto`. Otherwise base on `main`.

**Do not start before G0 and G2-EIE (W3)** (EXECUTION §1a). UP-3 … UP-6 are resolved by OD-3, OD-8, OD-9 and OD-14 §2;
no G0 question is needed for them. The adapter is fixture-agnostic and does not wait for G3.

## OBJECTIVE
Add the reusable Odoo CRM ingress adapter and the provider-neutral observed-association core. Expose them as the
Gate-reachable action `observed-association-ingest`. Reuse the existing tenant mapping resolver,
`RelationshipAssertion` and `PacketRouter.notify_relationship_sync` without changing their contracts (OD-14 §1). Hold no
Odoo business logic (OD-1, OD-3). Build no other ingestion capability (OD-14 §2).

## WRITE PATHS
- `app/services/crm/observed_association_core.py` (new).
- `app/services/crm/odoo_ingress.py` (new).
- `app/engines/observed_association_ingest.py` (new).
- `app/services/crm/observed_relationship_producer.py`: delegate to the core. Behaviour is unchanged.
- `app/core/config.py`: two settings (CONTRACTS §5).
- `app/main.py`: action constant, `ADVERTISED_ACTIONS` gating by a **separate default-off advertise flag**, exactly as `SWEEP_ACTIONS` is gated (:225-249), and the runtime-allowed set (near :366-382; moved by #537).
- `app/engines/orchestration_layer.py`: import, `register_handler` (calls from :49), and the log list. Anchors moved; re-verify at G1.
- `app/engines/handlers.py`: `get_handler_map` (:1954, moved) entry with a lazy import, like the existing lazy entries.
- `tools/l9_enrichment_manifest.yaml`: `contract_version` bumps for `main`, `handlers` and `orchestration_layer` **only**.
- `docs/contracts/observed-association-ingest.md` (new).
- `docs/contracts/dependencies/constellation-gate.yaml`: add the action.
- `docs/INVARIANTS.md`: C-13 note.
- Tests under `tests/unit/`, `tests/contracts/` and `tests/services/` (named below). Golden fixtures under `tests/fixtures/observed_association_ingest/`.

Do **not** write `AGENTS.md`, `TODO.md`, `tests/compliance/test_module_reachability.py`,
`app/services/chassis_handlers.py`, `.pre-commit-config.yaml`, `app/services/crm/odoo_client.py`, `writeback.py`, or
any tenant spec. (The spec waits for W3-M after G3.)

## SPEC

**Core (move, do not rewrite).**
- `ObservedAssociationFact` holds: provider, from type, from record id, to type, to record id, category, type id.
- `observed_evidence_ref(tenant_id, contract, fact)` keeps today's digest inputs and prefix
  `evidence:{provider}:association:`. With `provider="hubspot"` it is byte-identical to today's output.
- `assert_observed_association(*, tenant_id, fact, source_ref, router, correlation_id, send_observed_association) -> ObservedRelationshipResult`
  contains the producer's provider-free body: key and tenant defects (P:226-237), contract resolution (P:241-263),
  assertion build (P:287-320) and sync/outcome mapping (P:322-373).
- Keep `ProducerStatus` and `ObservedRelationshipResult` defined once. Move them to the core and re-export them from the
  producer, so existing imports keep working.
- Keep the **resolve-before-read** order for HubSpot: the producer still resolves the mapping before it calls HubSpot
  (`test_an_unresolvable_mapping_reads_nothing_and_sends_nothing`). If that needs the core split into a resolve half and
  an assert half, split it.

**Odoo adapter.**
- `translate(payload) -> (ObservedAssociationFact, source_ref)` or a typed refusal.
- It validates the CONTRACTS §2 shape exactly and applies the UP-4 rule, then checks every output against the IC-3
  grammar. Import the grammar regexes from `observed_association_contract.py`; never copy them.
- It holds no model list, no business words and no direction logic. It must not import `odoo_client.py`.

**Handler** `handle_observed_association_ingest(tenant, payload, packet=None)`, in this order:
1. Refuse `DISABLED` unless both `l9_observed_association_ingest_enabled` and `observed_association_send_enabled` are on.
2. Refuse `PROVIDER_NOT_BOUND` unless `packet` and `packet.provenance` exist and `packet.provenance.original_source_node`
   is in `settings.observed_association_ingest_sources.get(payload["provider"], [])`. Verify the attribute against the
   installed SDK (`constellation_node_sdk/gate/policy.py:53`) before coding.
3. Call the adapter; its refusal becomes `INVALID_INPUT`.
4. Call the core, with the tenant taken from the `tenant` argument (`packet.tenant.org_id`) and never from the payload.
5. Map to the result contract (CONTRACTS §3).

Refusals are typed like `SweepRefusedError(code, detail)`. The payload is checked for shape before step 2 only as far as
reading `provider` safely: a missing or non-string `provider` is `INVALID_INPUT`.

**Settings.** `l9_observed_association_ingest_enabled: bool = False`. `observed_association_ingest_sources` is parsed
from `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON`; anything malformed parses to `{}` and logs an error. Follow the
existing C-09 naming used by `l9_enrichment_sweep_enabled` (`config.py:214`). Do not reuse the sweep flag.

**Contract doc.** Record:
- the request and result contracts (copy CONTRACTS §2-§4);
- the trust chain (ARCHITECTURE §5);
- that `confidence=1.0` means association membership only (R09);
- no withdrawal path in v1; production waits on the OD-16 lifecycle (BLOCKERS P-7);
- that the action exists for Odoo push ingress, and that HubSpot and Salesforce pull paths are unchanged.

## Registration
These existing tests enumerate action sets. Extend them so each equality still holds with the new action. Never loosen
an assertion.
- `tests/unit/test_sweep_activation.py:65`, :108-137 (especially :134-135), :402.
- `tests/unit/test_enrichment_sweep.py:652-662`.
- `tests/services/test_gate_registration.py:106-132`: advertised must stay a strict subset of allowed, and every advertised action must be implemented.
- `tests/compliance/test_architecture.py:92`.

## Tests to add
- `tests/unit/test_observed_association_core.py`: HubSpot digest identity and neutrality (E01, E10).
- `tests/unit/test_odoo_ingress.py`: E05, E12, and the golden checksums.
- `tests/unit/test_observed_association_ingest_handler.py`: E03, E04, E06, E07, E08, E09, using a spy router to count resolutions and sends.
- `tests/contracts/test_observed_association_ingest_contract.py`: the contract doc and the fixtures agree.

## ACCEPTANCE
E01-E12, P01, P02, R01-R03, R06-R09 and X01-X03 from [../ACCEPTANCE.md](../ACCEPTANCE.md).

The existing suites must pass, **unedited except for the registration tests above** (each such edit is listed in the PR
body):
- `tests/unit/test_observed_relationship_producer.py`
- `tests/unit/test_eie_native_e6_observed_association.py`
- `tests/unit/test_observed_association_contract.py`
- `tests/contracts/test_observed_association_mirror_contract.py`
- `tests/unit/test_relationship_sync.py`

Run `make validate`, `make check`, `make test` (71 % coverage floor) and `make agent-check`. The integration rail is
W5's.

## Mapping (W3-M, after G3 only)
Stack a PR on W3 that adds to `domains/plasticos/spec.yaml` the exact G3 text (UP-9): the Facility `refnamespace`, the
`TRANSACTED_WITH` endpoint and the `observedfrom` key. Use the same bytes as W4-M's CEG pack edit.
`tests/contracts/test_observed_association_mirror_contract.py` must pass against W4-M's head.

## STOP AND ASK
- Any change to `RelationshipAssertion`, `packet_router.py`, the association-key grammar, or `gate_ingress.py`.
- Any HubSpot digest change.
- Any existing test, other than the registration tests above, that would need editing.

## PUBLISH
Use the [EXECUTION.md](../EXECUTION.md) §4 publication steps. Report `CTO-STATUS: ready-to-merge <pr> <head sha>`.
