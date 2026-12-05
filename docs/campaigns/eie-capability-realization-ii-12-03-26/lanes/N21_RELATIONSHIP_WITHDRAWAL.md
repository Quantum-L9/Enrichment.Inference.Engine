# N21 — Relationship-evidence withdrawal translation (joint v1, EIE side)

Status: SPEC, awaiting CTO approval. No code is written until it is approved.

| | |
|---|---|
| Authority | N21 contract v1 acceptance ([N21_CONTRACT_V1_ACCEPTANCE.md](N21_CONTRACT_V1_ACCEPTANCE.md), EIE #558). No D19 ruling exists. CEG counterpart lane M2-L9. |
| Branch | `agent/eie/n21-relationship-withdrawal`, from origin/main `33b8e67`. W3 #542 (`f5c17f8`) and N17 #541 (`fbe46a6`) have both merged. Not stacked. |
| Base contract | `docs/contracts/observed-association-ingest.md` (W3), §5: "No withdrawal path exists in v1." N21 adds that path. |
| Precedent | N17 joint retraction v1 (#541): wire names in one module (`app/engines/retraction_wire.py`); per-row answers through CEG's `l9.ceg.sync-ack/v1` `rows` (`id`, `outcome`, `reason`, `stored_version`, `incoming_version`); `withdrawal_not_newer` is already `retraction_wire.REASON_NOT_NEWER`. N21 follows the same pattern. |

## 0. Contract (CTO ASSIGN N21, restated)

**Unit.** One relationship evidence row, keyed by
`(_tenant, relationship_type, evidence_ref)`.

**Assert rows.** They gain an optional integer `evidence_version`:
- It is set by the source owner (Odoo) and carried unchanged by EIE.
- EIE never synthesizes or increments it.

**Withdraw row.** `{relationship_type, evidence_ref, from_id, to_id, evidence_version, op: "withdraw", reason}`.
`reason` is one of `facility_deactivated`, `partner_merged`,
`partner_archived`, `facility_flag_changed` or `source_invalidated`.

**Ordering.** CEG holds the last applied version, so it owns ordering:

| Incoming `evidence_version` vs stored | CEG answer |
|---|---|
| strictly greater | the withdrawal applies |
| equal | `withdrawal_not_newer` (a no-op) |
| lower | `stale_evidence_version` |

**Per-row acks.** EIE records each of these, and only `withdrawn` counts as
success:
- `withdrawn`
- `withdrawal_not_newer`
- `withdrawal_evidence_not_found`
- `withdrawal_not_owner`
- `stale_evidence_version`

**Ownership.** EIE withdraws only evidence it originally carried for that
source (§3).

**Flag.** `L9_RELATIONSHIP_WITHDRAWAL_ENABLED`, default off. With it off,
behaviour is byte-identical to #542: no `evidence_version` is sent, and a
withdraw op is refused.

**Expiry.** `expires_at` is unchanged and stays separate from withdrawal.

**Field-name rule.** Every wire name is provisional until CEG's M2-L9 head is
relayed. Each one lives in exactly one module,
`app/engines/relationship_withdrawal_wire.py` (§7), modelled on N17's
`retraction_wire.py`, and nothing else spells them.

**Hypothesis for Q1, to be confirmed against M2-L9.** The ack is the existing
`l9.ceg.sync-ack/v1`. A relationship row's `id` is its `evidence_ref`, and:
- a withdrawn row is absent from `rows` and counted in a summary member;
- any other answer is a `rows` entry, `outcome: refused` or `stale`, whose
  `reason` is one of the four non-success statuses.

If M2-L9 instead adds a dedicated block, as N17's `withdrawals` did, only
`_parse_relationship_withdrawal_ack` and the wire module change.

## 1. Ingress validation (`odoo_ingress.translate` and the handler)

The request stays `l9.observed_association_ingest/v1`. Two optional top-level
keys and one assertion-only key are added, and they are recognised **only
while the flag is on**:

| Key | Rule |
|---|---|
| `op` | `"assert"` (the default when absent) or `"withdraw"`. Any other value is refused as `INVALID_INPUT` ("unknown op"). |
| `evidence_version` | An int >= 1, not a bool. Required when `op == "withdraw"`; optional for an assert. A missing, bool, float, string, zero or negative value is `INVALID_INPUT`. |
| `reason` | Required when `op == "withdraw"`, forbidden on an assert. It must be one of the five reasons. Anything else is `INVALID_INPUT` ("unknown reason"). |

The `association` object is identical for both ops: `source_model`,
`source_record_id`, and `from`/`to` as `{model, record_id, field}`. A withdraw
names the same association it asserted, and never an `evidence_ref` (§3).

**Flag off.** The adapter's key sets are exactly #542's. `op`,
`evidence_version` and `reason` are unknown keys and are refused as
`INVALID_INPUT` by the existing unknown-key rule, so the behaviour is
byte-identical. A test pins the refusal detail text against #542's.

**Handler order.** #542's order holds. Withdrawal adds one step, between steps
1 and 2: a withdraw additionally needs `L9_RELATIONSHIP_WITHDRAWAL_ENABLED`,
and returns `DISABLED` without it. The provider binding (`PROVIDER_NOT_BOUND`)
applies to a withdraw exactly as to an assert.

## 2. Assert path: `evidence_version` carry-through

- `ObservedAssociationFact` (core) gains `evidence_version: int | None = None`.
  The adapter sets it from the request when the flag is on; it is `None`
  otherwise.
- `RelationshipAssertion` (packet_router) gains
  `evidence_version: int | None = None`.
- `relationship_assertion_defects` refuses a bool, non-int or < 1 value when it
  is present.
- `_relationship_sync_row` emits `evidence_version` only when it is not `None`.
  With the flag off the field is always `None`, so the row and its idempotency
  key are byte-identical to #542.
- `evidence_ref` stays a function of tenant, provider, endpoints, category, type
  id and namespaces. **The version is not hashed into it**, so a re-assert at a
  new version is the same evidence row in CEG.
- The HubSpot pull producer never sets a version, so it is unchanged.

## 3. Provenance: EIE withdraws only what it carried

EIE keeps no relationship ledger, so the check is constructive rather than a
lookup:

1. **The source is bound.** The withdraw must pass the same
   `PROVIDER_NOT_BOUND` check as an assert: the claimed `provider` must be bound
   to the Gate-attested caller.
2. **The reference is recomputed, never supplied.** The withdraw row's
   `evidence_ref` is `observed_evidence_ref(tenant, contract, fact)`, the exact
   function that built the asserted row. A request carrying `evidence_ref` (or
   any unknown key) is `INVALID_INPUT`.
   - The hash covers the tenant and the provider, so a caller bound to provider
     `p` can only ever name evidence EIE built for `p` in that tenant.
   - It cannot reach HubSpot-pulled evidence or another tenant's.
3. **The contract is the same.** The mapping is resolved through the same
   `resolve_observed_contract`, so the same `observedfrom` declaration and
   `relationship_type` apply. `CONTRACT_NOT_DECLARED` refuses before any send.
4. **The store has the last word.** CEG answers `withdrawal_not_owner` when the
   row's writer is not EIE, and `withdrawal_evidence_not_found` when EIE never
   carried it. EIE records both as refusals (§5).

## 4. Builder: the withdraw row

- A new frozen dataclass, `RelationshipWithdrawal`, in packet_router. Its fields
  are `subject_label`, `subject_id`, `relation_type`, `object_label`,
  `object_id`, `evidence_ref`, `evidence_version` and `reason`.
- It has its own `relationship_withdrawal_defects`, which requires all fields,
  an int version >= 1 and a reason in the closed set.
- `_relationship_withdraw_row(w)` produces
  `{relationship_type, evidence_ref, from_id, to_id, evidence_version, op: "withdraw", reason}`,
  with every key taken from the constants module.
- `PacketRouter.notify_relationship_withdrawal(tenant_id, withdrawal,
  correlation_id)` uses the same endpoint resolution as
  `notify_relationship_sync`, the same Gate `sync` action and the same
  `{"entity_type": ..., "batch": [row]}` envelope.
  - Its idempotency key is `eie:relwithdraw:{tenant}:{evidence_ref}:{digest(row + contract)}`,
    which is distinct from an assert's key. A retry of the same withdrawal
    reuses it.
- With the flag off, the method is not reachable: the handler refuses before
  building.

## 5. Ack parsing and the result

`relationship_withdrawal_ack(ack, entity_type, evidence_ref)` reads CEG's
per-row answer for exactly that `evidence_ref`, with key names from the
constants module. It returns one of:

| CEG row status | Result `status` | `outcome` | Caller action |
|---|---|---|---|
| `withdrawn` | `WITHDRAWN` | `synced` | Mark withdrawn. **The only success.** |
| `withdrawal_not_newer` | `WITHDRAWAL_NOT_NEWER` | `refused` | Permanent. Re-sending the same version cannot succeed. |
| `stale_evidence_version` | `STALE_EVIDENCE_VERSION` | `refused` | Permanent. |
| `withdrawal_evidence_not_found` | `WITHDRAWAL_EVIDENCE_NOT_FOUND` | `refused` | Permanent. |
| `withdrawal_not_owner` | `WITHDRAWAL_NOT_OWNER` | `refused` | Permanent. |
| no answer, or not exactly one row for this `evidence_ref` on this endpoint | `NOT_ACKNOWLEDGED` | `retryable` | Retry, same idempotency header. |
| Gate unreachable | `TRANSPORT_UNAVAILABLE` | `retryable` | Retry. |

- Every answer is logged as `relationship_withdrawal_answered`, with `tenant`,
  `evidence_ref`, `evidence_version`, `reason` and the CEG row status.
- The result object keeps #542's keys (`contract`, `outcome`, `status`,
  `evidence_ref`, `source_ref`, `mapping_verification`, `created`, `replayed`,
  `detail`). `created` and `replayed` are `false` for a withdrawal.
- The statuses above are additive values, emitted only for `op == "withdraw"`.

## 6. Files touched

The PR description lists every file. The third column notes files that W3
(#542) or N17 (#541) also changed.

| File | Change | Also in W3/N17 |
|---|---|---|
| `app/core/config.py` | `l9_relationship_withdrawal_enabled: bool = False` | yes (adds one field) |
| `app/engines/relationship_withdrawal_wire.py` | **new**: every wire name, the reasons, the ack statuses | no |
| `app/services/crm/odoo_ingress.py` | flag-gated `op`, `evidence_version` and `reason` validation | yes |
| `app/services/crm/observed_association_core.py` | `evidence_version` on the fact; `withdraw_observed_association` (§3) | yes |
| `app/engines/observed_association_ingest.py` | the withdraw branch, the flag step, the status mapping | yes |
| `app/engines/packet_router.py` | `evidence_version` on the assertion and row; `RelationshipWithdrawal`, row builder, `notify_relationship_withdrawal`, ack parser (reusing N17's ack v1 row parsing) | N17 |
| `docs/contracts/observed-association-ingest.md` | replace §5's "no withdrawal path" with the v1 withdrawal section; config table row | yes |
| `docs/contracts/dependencies/constellation-gate.yaml` | the withdraw row on the relationship `sync` | yes |
| `tests/fixtures/observed_association_ingest/*.withdraw.*.json` | **new** golden withdraw request and result | no |
| `tests/unit/test_relationship_withdrawal.py` | **new** | no |
| `tests/contracts/test_relationship_withdrawal_wire.py` | **new**: the contract doc in lockstep with the constants module; flag-off byte identity | no |
| `CHANGELOG.md` | entry | no |

Untouched: the HubSpot producer, `expires_at` handling, N17's
retraction path and wire module, and the W3 and N17 tests. Those tests must
stay green unedited; that is the flag-off identity proof.

## 7. Wire module (`relationship_withdrawal_wire.py`)

It mirrors `retraction_wire.py`: `Final` names, a docstring naming the CEG
PR they came from, and nothing read or written while the flag is off. It holds `OP_KEY`, `OP_ASSERT`, `OP_WITHDRAW`, `EVIDENCE_VERSION_KEY`,
`REASON_KEY`, `RELATIONSHIP_TYPE_KEY`, `WITHDRAW_REASONS` (frozenset of 5) and
`ACK_*` (the 5 CEG row statuses). It also holds the ack container key names,
`ACK_ROWS_KEY` and `ACK_ROW_STATUS_KEY`, which are provisional. Every value is
replaced from CEG M2-L9's head when relayed. Nothing else in `app/` spells
these strings, and a guard test greps for them.

## 8. Tests

### 8.1 Positive

- **Assert with flag on:**
  - `evidence_version` rides the row unchanged;
  - `evidence_ref` is identical to the version-less assert;
  - the idempotency key differs only through the row.
- **Withdraw with flag on:**
  - row shape and key set;
  - `evidence_ref` equals the asserted row's;
  - endpoint, envelope and idempotency key are stable across retries;
  - a `withdrawn` ack gives `synced` / `WITHDRAWN`.
- **Golden fixtures:** the withdraw request and result examples round-trip.

### 8.2 Negative (CTO list, plus the guards)

| Case | Expected |
|---|---|
| flag off: request with `op` | `INVALID_INPUT`, the same detail as #542, nothing sent |
| flag off: assert with `evidence_version` | `INVALID_INPUT`, nothing sent; `evidence_version` never on a row |
| flag off: rows and idempotency keys of #542's cases | byte-identical |
| flag on, ingest flag off | `DISABLED` |
| withdraw flag off, ingest on, `op: withdraw` | `INVALID_INPUT` (unknown key) |
| withdraw without `evidence_version` | `INVALID_INPUT` |
| `evidence_version` of `true`, `1.0`, `"2"`, `0`, `-1` | `INVALID_INPUT` |
| version not strictly greater: CEG answers `withdrawal_not_newer` / `stale_evidence_version` | `refused` / `WITHDRAWAL_NOT_NEWER` / `STALE_EVIDENCE_VERSION`; never `synced` |
| foreign evidence: CEG answers `withdrawal_not_owner` | `refused` / `WITHDRAWAL_NOT_OWNER` |
| foreign evidence: request supplies `evidence_ref` | `INVALID_INPUT`; the ref is never caller-chosen |
| foreign evidence: another provider's attested caller | `PROVIDER_NOT_BOUND`, zero sends |
| never carried: CEG answers `withdrawal_evidence_not_found` | `refused` / `WITHDRAWAL_EVIDENCE_NOT_FOUND` |
| unknown reason, missing reason, reason on an assert | `INVALID_INPUT` |
| unknown `op` (`"delete"`, `""`, `1`, `null`) | `INVALID_INPUT` |
| ack for another `evidence_ref`, two rows, a node-endpoint ack, an unknown status | `retryable` / `NOT_ACKNOWLEDGED` |
| `expires_at` / time keys on a withdraw | `INVALID_INPUT` (unchanged #542 rule) |

## 9. Questions

The questions are carried in the CTO-QUESTION that accompanies this file.

## 10. CTO rulings (CTO ANSWER N21 Q1-Q4) and as-built

These supersede §1-§8 where they differ.

| Q | Ruling | As built |
|---|---|---|
| Q1 | Build against the v1 names, held in one constants module. Publish only after they are confirmed against CEG M2-L9's PR head. | `app/engines/relationship_withdrawal_wire.py` is the only spelling. `withdrawal_not_newer` reuses N17's `retraction_wire.REASON_NOT_NEWER`. A contract test fails any other `app/` module that spells a withdrawal-only string. **Not published** until the names are confirmed. |
| Q2 | Use the existing `observed-association-ingest` route and `notify_relationship_sync`: no new Gate action and no new egress. | A withdraw is a `RelationshipAssertion` with `op="withdraw"`, built into the v1 row by `_relationship_sync_row` and sent by the same `notify_relationship_sync`, with the ack classified by `relationship_withdrawal_status`. |
| Q3 | EIE withdraws only evidence it carried, checked against what it previously sent for the same tenant, provider and attested source. Unknown evidence is refused locally. CEG's `withdrawal_not_owner` stays as the second check. | **New ledger** `relationship_evidence_ledger` (migration 008, `app/services/relationship_evidence_ledger.py`). An acknowledged assert records tenant, `evidence_ref`, provider, attested source node, endpoint, and the highest version seen (the first carrier is kept). Withdraw checks, all local and with nothing sent: unknown gives `WITHDRAWAL_EVIDENCE_NOT_FOUND`; another provider or source gives `WITHDRAWAL_NOT_OWNER`. |
| Q4 | `evidence_version` is an int >= 1 (bool refused). A withdrawal needs a version strictly greater than the last recorded one; with none recorded, refuse locally. | Equal gives `WITHDRAWAL_NOT_NEWER`; lower gives `STALE_EVIDENCE_VERSION`; none recorded gives `EVIDENCE_VERSION_NOT_RECORDED` (refused). CEG's ordering answers are still mapped. |

**Added statuses.**
- `EVIDENCE_VERSION_NOT_RECORDED` (refused).
- `LEDGER_UNAVAILABLE` (retryable): the ledger cannot be read, and nothing is sent.

**Ledger failure handling.**
- If an acknowledged assert cannot be recorded, the answer is `retryable/NOT_ACKNOWLEDGED`. The resend replays in CEG and records the evidence.
- If CEG's answer to a withdrawal cannot be recorded, CEG's answer still stands and the failure is logged.

**Files as built:**
- new: `app/engines/relationship_withdrawal_wire.py`;
- new: `app/services/relationship_evidence_ledger.py`;
- new: `migrations/versions/008_relationship_evidence_ledger.py`;
- edited: `app/core/config.py`;
- edited: `app/engines/packet_router.py`;
- edited: `app/services/crm/odoo_ingress.py`;
- edited: `app/services/crm/observed_association_core.py`;
- edited: `app/engines/observed_association_ingest.py`;
- edited: `docs/contracts/observed-association-ingest.md` (§3 table, §5, §6, new §7);
- edited: `docs/contracts/dependencies/constellation-gate.yaml`;
- edited: `docs/contracts/config/env-contract.yaml`;
- edited: `CHANGELOG.md`;
- new: `tests/unit/test_relationship_withdrawal.py`;
- new: `tests/contracts/test_relationship_withdrawal_contract.py`;
- new: two golden fixtures (`*.withdraw.request|result.example.json`).

The W3 and N17 tests are unedited and green.

## 11. Pinned to CEG M2-L9 (CTO RELAY, CEG PR #666 head `054b37f`)

This supersedes §1-§10 where they differ. The source is CEG
`docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L9/EVIDENCE.md`,
section "Hand-off to EIE (row contract)".

**Version bound.** `evidence_version` is an int >= 0, never a bool. CEG owns the
bound; this corrects the Q4 ruling. It applies to the ingress, the router
defects and the core checks. Version 0 is carried and ordered like any other.

**Assert row (flag on).**
- The row carries `op: "assert"`, and `evidence_version` when the request
  supplied one.
- EIE does not send the optional `relationship_type`.
- With the flag off, no `op`, `evidence_version` or `relationship_type` is
  sent, and no ack row is read. A test proves this.

**Withdraw row.** Unchanged: `{relationship_type, evidence_ref, from_id, to_id,
evidence_version, op: "withdraw", reason}`. Its `from_id` and `to_id` are the
association's recorded endpoints.

**Ack.** CEG sends `relationship_ack_schema = "ceg.relationship_withdrawal_ack.v1"`
and `relationship_rows`, in batch order. Each entry is `{index, evidence_ref, op,
outcome, stored_version, incoming_version}`, plus `detail` on
`withdrawal_row_invalid`. `relationship_row_outcome` reads exactly the index-0
entry whose `evidence_ref` and `op` match the row sent.

| Outcome | Result |
|---|---|
| `withdrawn` | `synced/WITHDRAWN` (withdraw row) |
| `reinstated` | `synced/REINSTATED` (a re-assert of withdrawn evidence; the ledger marks it carried again) |
| `withdrawal_not_newer`, `stale_evidence_version`, `withdrawal_evidence_not_found`, `withdrawal_not_owner`, `withdrawal_row_invalid` | the matching `refused` status, recorded |

A versioned assert that CEG refuses is `refused` and is not recorded as
carried. A withdraw row answered `reinstated`, or an ack with no schema or no
matching entry, is `retryable/NOT_ACKNOWLEDGED`.

**Status of CEG #666.** Core-green, but not yet audited or merged. The CTO will
relay any audit change.

## 12. Audit finding (#548, b11a88a): versioned-assert outcomes

The auditor showed that CEG #666 (engine/handlers.py) answers a versioned
assert row with one of five outcomes; §11 did not handle all of them.

| Outcome | EIE result | Recorded as carried |
|---|---|---|
| `created`, `replayed` | decided by the counts, as before | yes |
| `version_advanced` (a strictly newer assert of live evidence; both counts 0) | `synced/VERSION_ADVANCED` | yes, at the new version |
| `reinstated` | `synced/REINSTATED` | yes |
| `assertion_not_newer` | `refused/ASSERTION_NOT_NEWER` | no |

The wire now keeps separate outcome sets for each op: `WITHDRAW_OUTCOMES`,
`ASSERT_OUTCOMES` and `ASSERT_SUCCESS_OUTCOMES`. A withdraw row answered with
an assert-only outcome is `retryable/NOT_ACKNOWLEDGED`. The auditor's tests are
unedited.
