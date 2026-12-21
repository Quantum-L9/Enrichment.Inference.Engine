# W1: Odoo observed-association publisher (IB-Odoo_19)

Brief-Kind: builder. Campaign: EIE Capability Realization III. Contract id: `cr3-w1-odoo-publisher`.
Repository: `cryptoxdog/IB-Odoo_19`, base `Staging` at the SHA recorded at G1. Branch:
`agent/odoo/w1-observed-association-publisher`.

**Do not start before G3 (UP-9) and G2-ODOO are recorded.** G2-ODOO must name this unit, these write paths and the
AGENTS.md "Ask" items (UP-7): a new model, a new `ir.cron`, and a Gate integration change. The source model, admission
rule and identity below are the **provisional** UP-9 values; if G3 changes any of them, stop and write `CTO-QUESTION`.
The rejected exclusion fixture (OD-15) is not built.

## OBJECTIVE
Publish one association per **facility pair that has at least one closed `plasticos.load`**, read as
`pickup_partner_id` → `delivery_partner_id`, where both endpoints resolve to exactly one facility the publisher may
see. Send it through the existing Gate SDK bridge, as consumer node `odoo`, with action `observed-association-ingest`,
using the exact request contract `l9.observed_association_ingest/v1`. Record the result in a dedicated outbox keyed by
the pair. Odoo owns extraction, isolation, identity and direction (OD-3, OD-6). It derives nothing beyond closed loads.

Why a closed load (UP-9 (a), Odoo `eddd3fc`): the load state machine is forward-only and `closed` is terminal
(`plasticos_logistics/services/state_machine.py:9-20`); state changes only through `_transition` (`load.py:1089`, `:2662-2687`);
endpoints are locked from `dispatched` (`load.py:1117-1154`); `company_id` is fixed after `draft` (`load.py:561-583`, `:1071-1075`);
an evidenced load cannot be deleted (`load.py:938-952`).

## WRITE PATHS (final list recorded at G2-ODOO)
- `plasticos_gate/services/gate_observed_association.py` (new): the action name constant, the request builder and the
  result parser. It builds only the CONTRACTS §2 shape.
- `plasticos_gate/services/gate_client.py`: one `send_observed_association(...)`. Model it on `send_sweep_action`
  (`:459-486`): extra admission action on the **consumer** identity, through `_check_action_set`. It must never use
  the sync identity.
- An association outbox model (new), keyed unique by `(from facility id, to facility id)`. Fields: `state` (pending,
  sent, refused, failed), `attempts`, `last_status`, `last_detail`, `evidence_ref`, `request_digest`,
  `source_record_id` (the first closed load published for the pair, set once and never recomputed). Add its `ir.model.access` CSV row. The owning module is
  named at G2-ODOO (`plasticos_logistics` owns `plasticos.load`).
- A post-commit enqueue hook on the load's transition to `closed` only. The hook only enqueues; it never sends inline.
- A drain cron data file (new), **`active="False"`**, every 15 minutes, copying `cron_graph_sync_drain`. Add
  `ir.config_parameter` seeds: `plasticos_gate.observed_association_company_ids` (empty) and
  `plasticos_gate.observed_association_mode` (`off`, `shadow` or `live`; default `off`).
- Tests under `tests/` (repository `testpaths=["tests"]`) and the owning module's `tests/`.
- `docs/adr/ADR-023-observed-association-ingest.md` plus its row in `docs/adr/README.md`. ADR-011:57 requires a named
  action and an ADR note.
- Manifest and README `module_version` bumps for each module touched. `tests/test_readme_module_version_sync.py` must
  pass.

Nothing else. In particular, do not touch `graph_sync_outbox.py`, `gate_sync.py`, the sync identity, `res.partner`
fields, the load state machine, or the record rules.

## SPEC
1. **Eligibility.** All of the following must hold, or the pair is skipped and the reason stored:
   - at least one load for the pair is in state `closed`;
   - each endpoint resolves to exactly one facility (`plasticos_facility_profile/models/res_partner.py:175-197`): the
     partner itself if `is_facility = True`, else its single site child; zero or several candidates leave the pair
     unresolved;
   - both resolved facilities are active;
   - the load's `company_id` is in the configured allow-list (an empty allow-list publishes nothing);
   - both resolved facilities belong to that same `company_id` (an endpoint in another company is not published, I01), even when both companies are on the allow-list;
   - if `"is_private" in self.env["res.partner"]._fields`, neither endpoint nor its commercial partner has
     `is_private = True`.

   Apply these as an explicit search domain. The cron may run with elevated rights, but the published set must equal
   the explicit domain's result (I05). **Never derive pairs** from transactions, sister sites or anything but closed
   loads.
2. **Request.** Build CONTRACTS §2 exactly:
   - `source_model = "plasticos.load"`, `source_record_id` = the id of the first closed load published for the pair, stored in the outbox row and reused on every re-send;
   - `from = {model: "res.partner", record_id: <from facility id>, field: "pickup_partner_id"}`;
   - `to = {model: "res.partner", record_id: <to facility id>, field: "delivery_partner_id"}`.

   Send no tenant, no time field and no extra keys. The golden comparison is the fixture file's own bytes. That file is
   not `sort_keys` order: it begins with `contract`, then `provider`, then `association`, and its nested keys follow
   the same written order. Do not re-serialize it to compare it. The wire body is the SDK's encoding of the same dict.
3. **Idempotency header:** `odoo:oai:{tenant}:{source_model}:{source_record_id}:{sha256(body)[:16]}`. It is pair-level
   and stable because `source_record_id` is stored, not recomputed (O11).
4. **Result handling (CONTRACTS §3):**
   - parsed `outcome == "synced"` and `mapping_verification == "MAPPING_VERIFIED_BY_CEG"` → `sent` and store `evidence_ref`;
   - `refused` → `refused` (no retry);
   - `retryable` → increment `attempts` and leave `pending`;
   - an unparseable body, or a 200 with no `outcome` → `failed`, with the body digest stored. It is never `sent` (OD-11).
5. **Modes:** `off` sends nothing; `shadow` builds and stores the request digest only; `live` sends.
6. **Lifecycle:** there is no withdrawal in v1. A facility deactivated, a partner merged or archived, or `is_facility`
   changed after publication is not propagated. The ADR says so in its Consequences and cites OD-16 and BLOCKERS P-7.

## ACCEPTANCE (cite these ids in the PR)
O01, O03-O12 and I01-I05 from [../ACCEPTANCE.md](../ACCEPTANCE.md).

O05 uses the golden request copied **byte-for-byte** from the pack into
`tests/fixtures/observed_association_ingest/v1.request.example.json`. A test asserts its sha256 equals the pack's
SHA256SUMS line.

**Regression:** these must pass unedited:
- converge: `test_gate_converge_contract_scope.py`, `test_gate_converge_v2_codec.py`;
- match: `test_gate_match_contract.py`, `test_gate_match_receipts.py`, `test_matching_gate_orchestrator.py`, `test_match_retry_idempotency.py`, `test_match_start_access.py`;
- sync: `test_gate_sync_contract.py`, `test_gate_sync_identity.py`, `test_gate_sync_identity_audit.py`, `test_graph_sync_audit.py`, `plasticos_matching/tests/test_graph_sync_outbox.py`, `test_graph_sync_access.py`;
- sweep: `test_gate_enrichment_sweep_contract.py`, `test_enrichment_sweep_policy.py`;
- logistics: the existing load state-machine and load tests;
- boundary: `test_gate_single_egress.py`, `test_gate_sdk_invocation.py`, `tests/cron_contract.py`, `test_readme_module_version_sync.py`.

**Commands:** `make test`, `make cron-check`, `make pr-check`, and `make test-odoo` where the environment supports it.
Report each as PASS, FAIL or NOT RUN with the reason.

## STOP AND ASK
- Any change to `res.partner` schema, the record rules, `plasticos_security_base`, the load state machine, or the sync
  path.
- An existing test would need editing.
- `_check_action_set` cannot admit the action without changing its refusal of `sync`.

## PUBLISH
Use the [EXECUTION.md](../EXECUTION.md) §4 publication steps. Report `CTO-STATUS: ready-to-merge <pr> <head sha>` and
never merge.

## AMENDMENT 2026-12-20 (OD-28, OD-29; this section governs where it differs from the text above)

- **Gates.** G3 and G2-ODOO are recorded (OPERATOR_DECISIONS §G). The unit may start.
- **Owning module.** A new bridge module, `plasticos_relationship_publisher`, depending on `plasticos_gate` and
  `plasticos_security_base`. No existing module has both `plasticos.load` and the Gate client, and
  `plasticos_logistics` must not depend on `plasticos_gate`. No upstream module depends on the bridge.
- **ADR.** The next free root ADR number at publication time, not ADR-023 (numbers have moved on).
- **SPEC §6 is replaced: withdrawal v1 is in scope** ("Support corrections and withdrawals", OD-28). The contract is
  `docs/contracts/observed-association-ingest.md` §7.
  - The outbox row keeps a monotonic `evidence_version`, starting at 1 and sent with every request once the
    deployment's withdrawal flag is on.
  - A closed load cannot reopen (`"closed": []`), so support for a pair never shrinks through loads. A published pair
    is withdrawn only when an endpoint stops being eligible: facility deactivated or archived, partner merged,
    `is_facility` changed, or the record became private. The reason is one of CEG's `facility_deactivated`,
    `partner_archived`, `partner_merged`, `facility_flag_changed`, `source_invalidated`.
  - A pair is never withdrawn while it still has a closed load and both endpoints are eligible.
  - A pair that becomes eligible again is re-asserted with a newer `evidence_version`.
  - The drain re-evaluates published pairs; no `res.partner` field, hook or record rule is added.
- **Backfill.** A reconcile parameter pages closed loads by id and enqueues their pairs, as
  `plasticos.gate.graph_sync_reconcile` does for facilities. In `shadow` mode the run stores counts (closed loads,
  eligible pairs, skip reasons) and sends nothing. The legacy ERP import creates no `plasticos.load` rows, so the
  backfill covers Odoo-native closed loads only.
- **Unchanged:** eligibility (SPEC §1), the request (§2), the idempotency header (§3), result handling (§4), the modes
  (§5), the regression list and STOP AND ASK.
