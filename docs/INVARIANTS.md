# --- L9_META ---
# l9_schema: 1
# origin: l9-template
# engine: enrichment
# layer: [governance]
# tags: [L9_TEMPLATE, invariants, architecture, enforcement]
# owner: platform
# status: active
# token_estimate: 2834
# ssot_for: [invariants, architectural-rules, process-rules]
# load_when: [architectural_questions, invariant_lookup, refactor]
# references: [AGENTS.md, CI_WHITELIST_REGISTER.md]
# --- /L9_META ---

# INVARIANTS.md — Immutable Architectural Rules

**VERSION**: 2.3.0 | **SHA_BASELINE**: 358d15d | **LAST_REVIEWED**: 2026-04-11

> These rules must hold across ALL repository states.
> Violation of any CRITICAL invariant is grounds for immediate PR rejection.
> Gate sequence definition: see [AGENTS.md](AGENTS.md) (`make agent-check`).

---

## Contract to Invariant Cross-Reference

| AGENTS.md Contract | Invariant | Status |
|---|---|---|
| C-01 (API/engine boundary) | INV-2 | COVERED |
| C-02 (handler contract) | INV-6 | PARTIAL |
| C-03 (Tenant scoping) | INV-3 | GAP |
| C-04 (structlog only) | INV-4 | PARTIAL |
| C-07 (Cypher injection) | INV-7 | PARTIAL |
| C-09 (L9_ prefix) | INV-20 | PARTIAL |
| C-10 (no hardcoded creds) | INV-12 | COVERED |
| C-11 (transport immutability) | INV-15 | PARTIAL |
| C-13 (active transport bundle lockstep) | INV-1 | GAP |
| C-15 (coverage >= 71%) | INV-9 | COVERED |
| C-16 (Python 3.12+) | INV-11 | COVERED |
| C-18 (frozen ruff ignores) | INV-17 | GAP |
| C-20 (L9_META header) | INV-10 | PARTIAL |
| C-21 (SDK owns `/v1/execute`) | INV-1 | PARTIAL |

---

## Part A — Architectural Invariants

### INV-1: SDK Transport Ingress Governance
**Severity**: CRITICAL | **Enforcement**: PARTIAL — C-21 by test, C-13 lockstep by human review
**C-21 enforcement**: `tests/unit/test_gate_ingress.py` (the live app's one `/v1/execute` route is the SDK's; a packet that is not Gate-authored, not Gate-resolved, not from Gate, for another node, or outside the GATE-KEY-01 key binding gets 403 before any handler) and `tests/architecture/test_no_bespoke_gate_transport.py` (no local route or transport). Residual: outside staging/prod the key binding is off while `L9_GATE_SIGNING_KEY_IDS` is unset (logged `gate_signing_key_binding_unset`, warning level; the claim checks still run), no test drives a real Gate signature through the boundary, and C-13 lockstep has no mechanical check.
**Correction (2026-12-22)**: this residual previously said staging/prod start without `L9_GATE_SIGNING_KEY_IDS` and log an error. They do not start: `resolve_gate_key_binding` (`app/middleware/gate_ingress.py`) raises before middleware is installed or the server accepts connections (GATE-KEY-01), pinned by `tests/unit/test_gate_ingress.py` (`test_missing_gate_key_ids_refuse_startup_before_serving`, `test_live_app_import_refuses_missing_key_ids_before_serving`).
**Rule**: Production transport ingress is owned by the SDK runtime in `app/main.py`. `/v1/execute` must not be implemented or re-routed through deprecated local chassis dispatch artifacts. The active transport/runtime bundle is:
- `app/main.py`
- `app/api/v1/chassis_endpoint.py`
- `app/services/chassis_handlers.py`
- `app/engines/orchestration_layer.py`
- `app/engines/handlers.py`
- `app/engines/graph_sync_client.py`
- `app/engines/packet_router.py`
- `app/services/gate_client.py`
- `app/middleware/gate_ingress.py`

**Correction (2026-12-22)**: `app/engines/packet_router.py` and `app/services/gate_client.py` were missing from this list. AGENTS.md C-13 names all nine files; AGENTS.md is the authority and this list now matches it.

**C-13 note (2026-12-04, `observed-association-ingest`)**: the action is added in lockstep across `app/main.py` (`OBSERVED_ASSOCIATION_INGEST_ACTIONS` in `ADVERTISED_ACTIONS`, advertised only while `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED` is on; listed in `RUNTIME_ALLOWED_ACTIONS`), `app/engines/orchestration_layer.py` (`register_handler`, unconditional like the sweep) and `app/engines/handlers.py` (`get_handler_map`, lazy import). The handler lives in `app/engines/observed_association_ingest.py`, binds `payload.provider` to `packet.provenance.original_source_node` before any mapping resolution or send, takes the tenant from the packet only, and egresses only through `PacketRouter.notify_relationship_sync` (no new client). It answers `refused/DISABLED` while its flag or `observed_association_send_enabled` is off. Gate routing is Constellation.Gate PR #117 (merged 2026-12-04 as `1b599afb`; this note first said pending, corrected 2026-12-22). Contract: `docs/contracts/observed-association-ingest.md`; enforced by `tests/unit/test_observed_association_ingest_handler.py` (flags, binding, tenant, outcomes) and `tests/unit/test_sweep_activation.py` (advertisement under its own flag); `tests/services/test_gate_registration.py` covers it generically (advertised ⊂ runtime-allowed, advertised ⊆ implemented).

**C-13 note (2026-12-22, node `sync` id namespace)**: `app/engines/packet_router.py` only; no action, handler, client or wire shape is added. `notify_graph_sync`, the one send of an entity row, refuses a row whose id is not a graph ref in its endpoint's declared `refnamespace` before sending it (`id_outside_ref_namespace`; CEG's rule, `graph_ref_defect`). An endpoint that declares none is unconstrained. The two-writer guard and `graph_sync_failure_kind` are unchanged. Contract: `docs/contracts/data/graph_sync_intents.md` (*Ref namespace*) and `docs/contracts/dependencies/constellation-gate.yaml` (`sync.refusal`); enforced by `tests/unit/test_graph_sync_ref_namespace.py`.

**C-13 note (2026-12-23, Gate refusals and correlation id)**: `app/engines/packet_router.py` and `app/engines/handlers.py`; no action, client or payload shape is added. `graph_sync_failure_kind` reads the SDK's `retryable` and `status_code`: a node `sync` Gate refuses with 408 or 429 is retried, one refused 401, 403 or 404 is held (`deferred`, `gate_refused:<status>[:<code>]`) without spending an attempt and replayed once Gate admits the tenant's sync again, and any other 4xx is terminal. `_retry_allowed` is unchanged. The handlers read `header.correlation_id`; the durable intent keeps it and every `sync` sends it. Contract: `docs/contracts/data/graph_sync_intents.md` (*Gate refusals*, *Columns*) and `docs/contracts/dependencies/constellation-gate.yaml`; enforced by `tests/unit/test_graph_sync_gate_refusal.py` and `tests/integration/test_graph_sync_gate_refusal_pg.py`.

### INV-2: API / Engine Import Boundary
**Severity**: CRITICAL | **Enforcement**: COVERED
**Rule**: Pure engine modules under `engine/` and engine-only portions of `app/engines/` MUST NOT import FastAPI.

### INV-3: Tenant Scoping Completeness
**Severity**: CRITICAL | **Enforcement**: GAP
**Rule**: Every Neo4j query that reads or writes domain data MUST include tenant scoping.

### INV-4: Observability Config Locality
**Severity**: HIGH | **Enforcement**: PARTIAL
**Rule**: structlog configuration belongs to runtime/bootstrap code, not engine-only modules.

### INV-5: Infrastructure Immutability
**Severity**: HIGH | **Enforcement**: GAP
**Rule**: Docker/compose/deploy files require elevated review.

### INV-6: Handler Contract Stability
**Severity**: CRITICAL | **Enforcement**: PARTIAL
**Rule**: SDK-registered handlers must conform to the production handler contract. Optional SDK-supported context parameters must be explicitly documented where used. No undocumented signature drift.

### INV-7: Cypher Injection Prevention
**Severity**: CRITICAL | **Enforcement**: PARTIAL
**Rule**: All dynamic Cypher labels must use `sanitize_label()`. All values must be parameterized.

### INV-8: No EIE-Owned Match Gates or Scoring (CEG Owns Gate-Then-Score)
**Severity**: CRITICAL | **Enforcement**: PARTIAL
**Rule**: Gate-then-score (gate compilation precedes scoring) is Cognitive.Engine.Graphs' matching architecture, not an EIE stage. EIE owns no match gates, ranking rules, or scoring dimensions (ADR-010). A domain spec EIE loads may carry only `gates: []` and `scoring: {dimensions: []}`; `app/engines/domain_spec_schema.py` `_reject_ceg()` refuses any CEG-owned key, and `domains/plasticos/spec.yaml` declares the same split.
**Correction (2026-11-14)**: this id previously stated gate-then-score as an EIE invariant. The id is kept stable; the rule above supersedes that wording.

### INV-9: Coverage Threshold >= 71%
**Severity**: HIGH | **Enforcement**: COVERED
**Rule**: Test coverage must never drop below 71%.

### INV-10: L9_META Presence
**Severity**: MEDIUM | **Enforcement**: PARTIAL
**Rule**: Template-managed files must contain valid L9_META headers.

### INV-11: Python Version 3.12+
**Severity**: CRITICAL | **Enforcement**: COVERED
**Rule**: The codebase targets Python 3.12+.

### INV-12: Forbidden eval/exec/pickle
**Severity**: CRITICAL | **Enforcement**: PARTIAL
**Rule**: eval(), exec(), compile(), and pickle.loads() are forbidden in production code.

### INV-13: YAML SafeLoader
**Severity**: CRITICAL | **Enforcement**: PARTIAL
**Rule**: All YAML loading must use `yaml.safe_load()`.

### INV-14: Zero-Stub Protocol
**Severity**: HIGH | **Enforcement**: PARTIAL
**Rule**: No pass, ..., or TODO may exist in committed production code outside allowed contexts.

### INV-15: SDK Transport Immutability
**Severity**: CRITICAL | **Enforcement**: PARTIAL
**Rule**: `TransportPacket` and SDK transport objects MUST NOT be mutated after construction. Deprecated local chassis dict envelopes are not part of the production boundary and must not be treated as the constitutional transport contract.

---

## Part B — Process Invariants

### INV-16: Directory Structure Stability
**Severity**: HIGH | **Enforcement**: GAP
**Rule**: Top-level directories may not be added or renamed without architecture approval.

### INV-17: Ruff Ignore List Immutability
**Severity**: HIGH | **Enforcement**: GAP
**Rule**: The ruff ignore list in `pyproject.toml` is frozen.

### INV-18: Test Marker Completeness
**Severity**: MEDIUM | **Enforcement**: PARTIAL
**Rule**: Tests must follow repo marker conventions.

### INV-19: Agent Check Gate Sequence
**Severity**: HIGH | **Enforcement**: COVERED
**Rule**: The 7-gate `make agent-check` sequence is mandatory pre-commit verification.

### INV-20: Environment Variable Prefix Convention
**Severity**: MEDIUM | **Enforcement**: PARTIAL
**Rule**: Application-level environment variables use `L9_` prefix except explicitly allowed infrastructure-standard names.

---

## Deprecated Compatibility Artifacts

These files may exist in the repository but are excluded from the active transport constitution:

- `chassis/envelope.py`
- `chassis/router.py`
- `chassis/registry.py`

Any PR that attempts to reintroduce them into production dispatch violates INV-1.

---

## Enforcement Coverage Summary

| Status | Count | Invariants |
|---|---|---|
| COVERED | 4 | INV-2, INV-9, INV-11, INV-19 |
| PARTIAL | 12 | INV-1, INV-4, INV-6, INV-7, INV-8, INV-10, INV-12, INV-13, INV-14, INV-15, INV-18, INV-20 |
| GAP | 4 | INV-3, INV-5, INV-16, INV-17 |
