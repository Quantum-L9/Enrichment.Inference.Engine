# W1: Odoo observed-association publisher (IB-Odoo_19)

Brief-Kind: builder. Campaign: EIE Capability Realization III. Contract id: `cr3-w1-odoo-publisher`.
Repository: `cryptoxdog/IB-Odoo_19`, base `Staging` at the SHA recorded at G1. Branch:
`agent/odoo/w1-observed-association-publisher`.

**Do not start before G0 (UP-1, UP-3, UP-4, UP-5, UP-7) and G2-ODOO are recorded.** G2-ODOO must name this unit, these
write paths and the AGENTS.md "Ask" items: a new model, a new `ir.cron`, and a Gate integration change.

## OBJECTIVE
Publish each **stored, active, unexpired** `plasticos.match.exclusion` whose supplier and buyer are both facilities that
the publisher may see. Send it through the existing Gate SDK bridge, as consumer node `odoo`, with action
`observed-association-ingest`, using the exact request contract `l9.observed_association_ingest/v1`. Record the result
in a dedicated outbox. Odoo owns extraction, isolation, identity and direction (OD-3, OD-6). It derives nothing.

## WRITE PATHS
- `plasticos_gate/services/gate_observed_association.py` (new): the action name constant, the request builder and the
  result parser. It builds only the CONTRACTS §2 shape.
- `plasticos_gate/services/gate_client.py`: one `send_observed_association(...)`. Model it on `send_sweep_action`
  (`:459-486`): extra admission action on the **consumer** identity, through `_check_action_set`. It must never use
  the sync identity.
- `plasticos_matching/models/observed_association_outbox.py` (new): a model keyed by
  `(source_model, source_record_id)`, unique. Fields: `state` (pending, sent, refused, failed), `attempts`,
  `last_status`, `last_detail`, `evidence_ref`, `request_digest`. Add its `ir.model.access` CSV row.
- `plasticos_matching/models/match_exclusion.py`: a post-commit enqueue hook on create and write of `active`,
  `expiry_date`, `supplier_partner_id` and `buyer_partner_id`. The hook only enqueues; it never sends inline.
- `plasticos_matching/data/observed_association_cron.xml` (new): a drain cron, **`active="False"`**, every 15 minutes,
  copying `cron_graph_sync_drain`. Add `ir.config_parameter` seeds: `plasticos_gate.observed_association_company_ids`
  (empty) and `plasticos_gate.observed_association_mode` (`off`, `shadow` or `live`; default `off`).
- Tests under `tests/` (repository `testpaths=["tests"]`) and `plasticos_matching/tests/`.
- `docs/adr/ADR-023-observed-association-ingest.md` plus its row in `docs/adr/README.md`. ADR-011:57 requires a named
  action and an ADR note.
- Manifest and README `module_version` bumps for `plasticos_gate` (from 19.0.1.15.0) and `plasticos_matching` (from
  19.0.3.4.2). `tests/test_readme_module_version_sync.py` must pass.

Nothing else. In particular, do not touch `graph_sync_outbox.py`, `gate_sync.py`, the sync identity, `res.partner`
fields, or the record rules.

## SPEC
1. **Eligibility.** All of the following must hold, or the row is skipped and the reason stored:
   - the exclusion has `active = True`;
   - it has no `expiry_date`, or the expiry is in the future;
   - both partners exist and are active;
   - both have `is_facility = True`;
   - both have `company_id` in the configured allow-list (an empty allow-list publishes nothing);
   - if `"is_private" in self.env["res.partner"]._fields`, both have `is_private = False`.

   Apply these as an explicit search domain. The cron may run with elevated rights, but the published set must equal
   the explicit domain's result (I05). **Never derive pairs** (no sister sites, no transactions). If the operator's G0
   answer to UP-1 differs, stop and write `CTO-QUESTION`.
2. **Request.** Build CONTRACTS §2 exactly:
   - `source_model = "plasticos.match.exclusion"`, `source_record_id = exclusion.id`;
   - `from = {model: "res.partner", record_id: supplier.id, field: "supplier_partner_id"}`;
   - `to = {model: "res.partner", record_id: buyer.id, field: "buyer_partner_id"}`.

   Send no tenant, no time field and no extra keys. Serialize with sorted keys and two-space indent only for the golden
   comparison; the wire body is the SDK's encoding of the same dict.
3. **Idempotency header:** `odoo:oai:{tenant}:{source_model}:{source_record_id}:{sha256(body)[:16]}`.
4. **Result handling (CONTRACTS §3):**
   - parsed `outcome == "synced"` and `mapping_verification == "MAPPING_VERIFIED_BY_CEG"` → `sent` and store `evidence_ref`;
   - `refused` → `refused` (no retry);
   - `retryable` → increment `attempts` and leave `pending`;
   - an unparseable body, or a 200 with no `outcome` → `failed`, with the body digest stored. It is never `sent` (OD-11).
5. **Modes:** `off` sends nothing; `shadow` builds and stores the request digest only; `live` sends.
6. **Lifecycle:** deactivation or deletion does not retract the edge (UP-8). The ADR says so in its Consequences.

## ACCEPTANCE (cite these ids in the PR)
O01, O03-O10 and I01-I05 from [../ACCEPTANCE.md](../ACCEPTANCE.md).

O05 uses the golden request copied **byte-for-byte** from the pack into
`tests/fixtures/observed_association_ingest/v1.request.example.json`. A test asserts its sha256 equals the pack's
SHA256SUMS line.

**Regression:** these must pass unedited:
- converge: `test_gate_converge_contract_scope.py`, `test_gate_converge_v2_codec.py`;
- match: `test_gate_match_contract.py`, `test_gate_match_receipts.py`, `test_matching_gate_orchestrator.py`, `test_match_retry_idempotency.py`, `test_match_start_access.py`;
- sync: `test_gate_sync_contract.py`, `test_gate_sync_identity.py`, `test_gate_sync_identity_audit.py`, `test_graph_sync_audit.py`, `plasticos_matching/tests/test_graph_sync_outbox.py`, `test_graph_sync_access.py`;
- sweep: `test_gate_enrichment_sweep_contract.py`, `test_enrichment_sweep_policy.py`;
- boundary: `test_gate_single_egress.py`, `test_gate_sdk_invocation.py`, `tests/cron_contract.py`, `test_readme_module_version_sync.py`.

**Commands:** `make test`, `make cron-check`, `make pr-check`, and `make test-odoo` where the environment supports it.
Report each as PASS, FAIL or NOT RUN with the reason.

## STOP AND ASK
- Any change to `res.partner` schema, the record rules, `plasticos_security_base`, or the sync path.
- An existing test would need editing.
- `_check_action_set` cannot admit the action without changing its refusal of `sync`.

## PUBLISH
Use the [EXECUTION.md](../EXECUTION.md) §4 publication steps. Report `CTO-STATUS: ready-to-merge <pr> <head sha>` and
never merge.
