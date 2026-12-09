# IV-E import inventory — evidence for operator decision OD-10

**This document is evidence for operator decision OD-10 and changes nothing.**
It inventories every reference to three modules under `app/` that are not on the
live request path. It deletes, retires, moves and edits nothing; the three
modules and their tests are left exactly as found. Whether to wire, keep or
retire any of them is OD-10's decision, not this document's.

- Derived from: `Quantum-L9/Enrichment.Inference.Engine` `main` @ `8f0627e921049acf717e36c5b3ab4cf0ba07ca0e`.
- Supersedes as input: EIE #573 (head `22fc8080`), produced by a PEC container and
  treated here as unverified. Each disagreement is listed in
  `docs/campaigns/EIE-CEG-CONV/lanes/EIE-IV-E-INVENTORY-V2.md` (Corrections).
- Pinned by: `tests/unit/test_iv_e_import_inventory.py`.

| Census | Dotted module | File | Runtime reachability on `main` |
|---|---|---|---|
| Section 1 | `app.engines.graph_sync_client` | `app/engines/graph_sync_client.py` | **Not loaded.** No importer. `STAGED_ARTIFACTS` (EIE-006). |
| Row 27 | `app.services.workers.schema_promotion_worker` | `app/services/workers/schema_promotion_worker.py` | **Loaded, never constructed.** Imported by its package; `app.main` loads it. |
| Row 28 | `app.services.contract_enforcement` | `app/services/contract_enforcement.py` | **Not loaded.** No importer. `UNREACHABLE_BASELINE`. |

## Method

Every pass reads only files tracked by git at the revision above.

1. **Static imports (ast).** Every `*.py` under `app/`, `scripts/` and `tools/`
   is parsed; `Import` and `ImportFrom` nodes anywhere in the tree (function-local
   imports included) are collected, with relative imports resolved against the
   importer.
2. **Dynamic and string imports (ast).** Every `importlib.import_module(...)` and
   `__import__(...)` call across **all** tracked `*.py` (tests included) is
   collected. No call in `app/`, `scripts/` or `tools/` takes a non-literal
   argument, and no literal names any of the three modules or their packages
   `app.services.workers` / `app.engines`. (Test-side:
   `tests/contracts/test_domain_registry_contract.py:79` imports
   `app.services.pg_store`, which, like any `app.services` import, loads the
   worker module through the package re-export below.)
3. **Load probe.** `TESTING=true python -c "import app.main"` in a fresh
   interpreter, then `sys.modules` membership for each module. This is the
   container entry point: `Dockerfile:63` and `Dockerfile.prod:71` run
   `uvicorn app.main:app`.
4. **Text references.** `git grep -n -I -E` for each module name and its public
   symbols (`GraphSyncClient`; `SchemaPromotionWorker`; `ContractViolationError`,
   `enforce_transport_packet`, `build_graph_sync_packet`,
   `build_schema_proposal_packet`, `build_enrich_result_packet`) across every
   tracked text file, excluding `uv.lock`, this document and its test.
5. **Packaging and deployment.** `pyproject.toml` declares no `[project.scripts]`
   and no entry points. `Dockerfile`, `Dockerfile.prod`, `docker-compose.yml`,
   `docker-compose.prod.yml`, `.dockerignore`, `.github/`, `infra/`, `scripts/`,
   `migrations/`, `chassis/` and `monitoring/` contain no reference to any of the
   three modules (read only). No `*.egg-info` is tracked; a local
   `SOURCES.txt` is a build artifact, not repository content.

## Classification key

- **self** — inside the module's own file (definitions, log event names, docstring).
- **runtime (static import)** — an import statement under `app/` that executes when its file loads.
- **runtime** — another executing line under `app/` (for example an `__all__` entry).
- **comment** — a comment or docstring line under `app/`; never executes.
- **test / test (static import)** — under `tests/`.
- **tooling** — `tools/`, `scripts/`, `Repo.mk`, `Makefile` or `pyproject.toml`.
- **config** — `config/`.
- **documentation** — everything else: `docs/`, root `*.md` (including `AGENTS.md` C-13), `reports/`.

Rows are generated, one per matching line; the `Reference` column is the line
text (backticks shown as `'`, long lines truncated).

---

## 1. `app.engines.graph_sync_client` (census section 1)

### Runtime-reachability summary

- **Static importers under `app/`, `scripts/`, `tools/`: none.** The three `app/`
  hits outside the module are comments (`orchestration_layer.py:99`, `:104`;
  `gate_client.py:122`).
- **Dynamic importers: none.**
- **Loaded by `import app.main`: no.**
- **Declared:** `STAGED_ARTIFACTS` in `tests/compliance/test_module_reachability.py:71`
  (EIE-006). `AGENTS.md:178` (C-13) keeps it in the transport-contract lockstep set,
  so it is contract surface with no running path; `app/engines/packet_router.py` is
  the live EIE → Gate → CEG egress.
- **Tooling that names the file without importing it:** `tools/verify_contracts.py:162`
  (critical-file existence list) and `tools/l9_enrichment_manifest.yaml:50`
  (manifest path). Three compliance tests read its source as part of the
  active-bundle file list (`test_architecture.py:18`, `test_banned_patterns.py:18`,
  `test_import_resolution.py:17`); none imports it.

### References

| Path:line | Classification | Reference |
|---|---|---|
| `AGENTS.md:42` | documentation | \| 'app/engines/graph_sync_client.py' \| T4 \| Gate transport contract \| |
| `AGENTS.md:83` | documentation | \| 'app/engines/graph_sync_client.py' \| Platform team \| T4+ \| |
| `AGENTS.md:178` | documentation (AGENTS.md C-13) | ...py', 'app/engines/handlers.py', 'app/engines/graph_sync_client.py', 'app/engines/packet_router.py', 'app/servi... |
| `CLAUDE.md:53` | documentation | \| 'app/engines/graph_sync_client.py' \| No reachable method. Declared in 'tests/compliance/test_module_reachabi... |
| `CLAUDE.md:62` | documentation | names three modules: 'app.engines.graph_sync_client' (above), |
| `app/engines/graph_sync_client.py:31` | self | logger = structlog.get_logger("graph_sync_client") |
| `app/engines/graph_sync_client.py:34` | self | class GraphSyncClient: |
| `app/engines/orchestration_layer.py:99` | comment | # GraphSyncClient constructed in register(). Neither had a caller: the client was |
| `app/engines/orchestration_layer.py:104` | comment | # that never sends anything. The construction is gone; graph_sync_client.py itself |
| `app/services/gate_client.py:122` | comment | # safe_float, as app/engines/graph_sync_client.py already calls it: a |
| `config/contracts/repository_contract_pairs.yaml:91` | config | description: "GraphSyncClient packet action must be a CEG-owned Gate action (Constellation.Gate CANONICAL_ACTI... |
| `docs/AI_AGENT_REVIEW_CHECKLIST.md:45` | documentation | ...py', 'app/engines/handlers.py', 'app/engines/graph_sync_client.py', or 'app/middleware/gate_ingress.py' withou... |
| `docs/ARCHITECTURE.md:55` | documentation | │  ├── graph_sync_client.py     (Gate transport)                  │ |
| `docs/ARCHITECTURE.md:130` | documentation | * 'app/engines/graph_sync_client.py' — contract surface, **not** a live path |
| `docs/ARCHITECTURE.md:138` | documentation | > the SDK runtime), and 'app/engines/graph_sync_client.py' has no reachable |
| `docs/ARCHITECTURE.md:168` | documentation | \| 'app/engines/graph_sync_client.py'   \| Platform       \| T4   \| |
| `docs/AUDIT-2026-03-31.md:43` | documentation | │   │   ├── graph_sync_client.py             ← Pushes enriched data to Neo4j graph layer |
| `docs/AUDIT-2026-03-31.md:187` | documentation | └── graph_sync_client    → Neo4j (KGE layer) |
| `docs/AUDIT-2026-03-31.md:376` | documentation | ### Graph Sync ('graph_sync_client.py') |
| `docs/AUDIT-2026-03-31.md:505` | documentation | \| EIE → Neo4j ('graph_sync_client.py') \| EIE → Graph \| Bolt/asyncio \| Wired (env-dependent) \| |
| `docs/CLAUDE.md:52` | documentation | \| 'app/engines/graph_sync_client.py' \| No reachable method. Declared in 'tests/compliance/test_module_reachabi... |
| `docs/FILE_INDEX_FOR_AGENTS.md:83` | documentation | - 'app/engines/graph_sync_client.py' |
| `docs/INVARIANTS.md:57` | documentation | - 'app/engines/graph_sync_client.py' |
| `docs/REPO_MAP.md:72` | documentation | \| app/engines/graph_sync_client.py \| Gate transport client \| Platform \| T4 \| @cryptoxdog \| |
| `docs/REPO_MAP.md:116` | documentation | \| 'app/engines/graph_sync_client.py' \| Gate-only outbound transport \| No raw peer HTTP \| |
| `docs/adr/ADR-011-side-effect-coordinator.md:8` | documentation | 'orchestration_layer.enrich_and_sync' (GraphSyncClient + PacketRouter), and |
| `docs/adr/ADR-011-side-effect-coordinator.md:20` | documentation | One persistence/dispatch/event per semantic request. GraphSyncClient remains |
| `docs/campaigns/eie-capability-realization-12-02-26/AUDIT.md:62` | documentation | - 'app/engines/graph_sync_client.py' competes with packet router; side-effect coordinator owns durable retries... |
| `docs/campaigns/eie-capability-realization-12-02-26/EVIDENCE_DETAIL.md:13` | documentation | - Graph sync: app/engines/graph_sync_client.py dormant alternative to packet_router.py. side_effect_coordinato... |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/OVERLAP.md:31` | documentation | ...', 'orchestration_layer.py', 'handlers.py', 'graph_sync_client.py', 'packet_router.py', 'gate_client.py' and '... |
| `docs/campaigns/eie-ceg-gate/A1_CONTRACT_MATRIX.md:55` | documentation | ...' \| graph ('hco:22') \| consumer (EIE sender 'GraphSyncClient' is dead code, 'orchestration_layer.py:96-103') \|... |
| `docs/campaigns/last-mile-11-30-26/lanes/EMPTY-CONVERGE.md:83` | documentation | - The one keyword 'action="sync"' is in 'app.engines.graph_sync_client'. It is |
| `docs/campaigns/last-mile-11-30-26/lanes/L5-D-sync-ack.md:9` | documentation | 'app/engines/handlers.py', 'app/engines/graph_sync_client.py', |
| `docs/contracts/dependencies/constellation-gate.yaml:4` | documentation | #           app/engines/graph_sync_client.py, app/main.py, |
| `docs/contracts/dependencies/constellation-gate.yaml:84` | documentation | source_file: app/engines/graph_sync_client.py |
| `docs/gap-fixes-sdk-README.md:26` | documentation | \| 'GraphSyncClient' HTTP calls \| 'GateClient.send_to_gate()' \| |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:34` | documentation | - 'app/engines/graph_sync_client.py' |
| `tests/compliance/test_architecture.py:18` | test | REPO_ROOT / "app" / "engines" / "graph_sync_client.py", |
| `tests/compliance/test_banned_patterns.py:18` | test | REPO_ROOT / "app" / "engines" / "graph_sync_client.py", |
| `tests/compliance/test_import_resolution.py:17` | test | REPO_ROOT / "app" / "engines" / "graph_sync_client.py", |
| `tests/compliance/test_module_reachability.py:71` | test | "app.engines.graph_sync_client": ( |
| `tests/contracts/tier2/test_empty_converge_contract.py:227` | test | assert keyword_senders <= {"app.engines.graph_sync_client"} |
| `tests/contracts/tier2/test_empty_converge_contract.py:228` | test | assert "app.engines.graph_sync_client" in STAGED_ARTIFACTS |
| `tests/unit/test_orchestration_layer.py:36` | test | # EIE-006: no GraphSyncClient patch — register() no longer constructs one. |
| `tests/unit/test_orchestration_layer.py:55` | test | assert not hasattr(orchestration_layer, "GraphSyncClient") |
| `tools/l9_enrichment_manifest.yaml:50` | tooling | - path: app/engines/graph_sync_client.py |
| `tools/verify_contracts.py:162` | tooling | "app/engines/graph_sync_client.py", |
| `workflow_state.md:78` | documentation | - Gate-only egress is active in 'app/engines/graph_sync_client.py', 'app/engines/packet_router.py', and 'app/s... |

---

## 2. `app.services.workers.schema_promotion_worker` (census row 27)

### Runtime-reachability summary

- **Direct static importer: one.** `app/services/workers/__init__.py:16`
  (`from .schema_promotion_worker import SchemaPromotionWorker`).
- **Re-export: one.** `app/services/__init__.py:59` (`from .workers import
  SchemaPromotionWorker`). Because `app/services/__init__.py` runs on **every**
  import of any `app.services.*` module, the worker module is **loaded whenever
  the application starts**.
- **Dynamic importers: none.**
- **Loaded by `import app.main`: yes** (load probe). The class is **never
  constructed or started**: no `SchemaPromotionWorker(` call under `app/` or
  `scripts/`, pinned by G08
  (`tests/unit/test_schema_evolution_holds.py::test_promotion_worker_is_not_started_by_the_application`).
- **Declared:** in neither `STAGED_ARTIFACTS` nor `UNREACHABLE_BASELINE`, because
  the import graph reaches it.
- **Constructed only by tests:** `tests/services/test_schema_promotion_worker.py:23`,
  `tests/unit/test_schema_evolution_holds.py:100`,
  `tests/contracts/tier2/test_convergence_signals_contract.py:101`.

### References

| Path:line | Classification | Reference |
|---|---|---|
| `Repo.mk:173` | tooling | tests/services/test_schema_promotion_worker.py \ |
| `app/services/__init__.py:59` | runtime (static import) | from .workers import SchemaPromotionWorker |
| `app/services/__init__.py:113` | runtime | "SchemaPromotionWorker", |
| `app/services/workers/__init__.py:4` | comment | - SchemaPromotionWorker: Auto-promotes discovered schema fields |
| `app/services/workers/__init__.py:16` | runtime (static import) | from .schema_promotion_worker import SchemaPromotionWorker |
| `app/services/workers/__init__.py:19` | runtime | "SchemaPromotionWorker", |
| `app/services/workers/schema_promotion_worker.py:2` | self | schema_promotion_worker.py |
| `app/services/workers/schema_promotion_worker.py:45` | self | class SchemaPromotionWorker: |
| `app/services/workers/schema_promotion_worker.py:87` | self | logger.info("schema_promotion_worker_started") |
| `app/services/workers/schema_promotion_worker.py:114` | self | logger.info("schema_promotion_worker_cancelled") |
| `docs/campaigns/eie-capability-realization-12-02-26/AUDIT.md:52` | documentation | ..., reject stale/rejected candidates. Separate schema_promotion_worker writes mutable KB schema and emits promot... |
| `docs/campaigns/eie-capability-realization-12-02-26/EVIDENCE_DETAIL.md:20` | documentation | ...ant/domain, node, digest and applied fields. schema_promotion_worker.py exported but no startup; Redis schema.... |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:72` | documentation | \| 'schema_promotion_worker.py' exported, no startup \| unchanged \| 'app/services/workers/schema_promotion_worke... |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:151` | documentation | ...sal_node_ownership.py', 'tests/services/test_schema_promotion_worker.py' \| |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:263` | documentation | ...ication stays the sole effective-spec path. 'SchemaPromotionWorker' is never enabled. |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:273` | documentation | \| 'SchemaPromotionWorker' has no startup (section 1.3) \| Never enabled (D8): held outside the effective-spec c... |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:305` | documentation | .../core/auth.py' (#488), 'app/services/workers/schema_promotion_worker.py' (never enabled), 'app/services/pg_sto... |
| `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:12` | documentation | - The Redis 'SchemaPromotionWorker' is never enabled. |
| `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:35` | documentation | - G08: 'SchemaPromotionWorker' driven against a temp KB root leaves the effective native root untouched. |
| `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:61` | documentation | ...', 'app/core/auth.py', 'app/services/workers/schema_promotion_worker.py' or 'app/services/chassis_handlers.py'... |
| `docs/runbooks/native-domain-publication.md:139` | documentation | \| 'app/services/workers/schema_promotion_worker.py::SchemaPromotionWorker' \| Exported by worker/services packa... |
| `docs/runbooks/native-domain-publication.md:145` | documentation | ... publication workflow. The same file drives 'SchemaPromotionWorker' against a temporary KB root and proves the... |
| `tests/contracts/tier2/test_convergence_signals_contract.py:91` | test | def test_schema_promotion_worker_instantiates(): |
| `tests/contracts/tier2/test_convergence_signals_contract.py:92` | test | """SchemaPromotionWorker must instantiate with Settings.""" |
| `tests/contracts/tier2/test_convergence_signals_contract.py:96` | test (static import) | from app.services.workers import SchemaPromotionWorker |
| `tests/contracts/tier2/test_convergence_signals_contract.py:101` | test | worker = SchemaPromotionWorker(settings=mock_settings, kb_root=Path("/tmp/test_kb")) |
| `tests/contracts/tier2/test_convergence_signals_contract.py:110` | test | assert hasattr(workers, "SchemaPromotionWorker") |
| `tests/services/test_schema_promotion_worker.py:13` | test (static import) | from app.services.workers.schema_promotion_worker import ( |
| `tests/services/test_schema_promotion_worker.py:18` | test | SchemaPromotionWorker, |
| `tests/services/test_schema_promotion_worker.py:22` | test | def _worker(kb_root: Path) -> SchemaPromotionWorker: |
| `tests/services/test_schema_promotion_worker.py:23` | test | return SchemaPromotionWorker( |
| `tests/unit/test_schema_evolution_holds.py:6` | test | * ''SchemaPromotionWorker'' -- a threshold-only KB writer. It is never enabled; |
| `tests/unit/test_schema_evolution_holds.py:35` | test (static import) | from app.services.workers.schema_promotion_worker import ( |
| `tests/unit/test_schema_evolution_holds.py:39` | test | SchemaPromotionWorker, |
| `tests/unit/test_schema_evolution_holds.py:100` | test | worker = SchemaPromotionWorker( |
| `tests/unit/test_schema_evolution_holds.py:152` | test | if relative == "app/services/workers/schema_promotion_worker.py": |
| `tests/unit/test_schema_evolution_holds.py:154` | test | if re.search(r"\bSchemaPromotionWorker\s*\(", path.read_text(encoding="utf-8")): |

---

## 3. `app.services.contract_enforcement` (census row 28)

### Runtime-reachability summary

- **Static importers under `app/`, `scripts/`, `tools/`: none.**
- **Dynamic importers: none.**
- **Loaded by `import app.main`: no.** (`app/services/__init__.py` does not import it.)
- **Declared:** `UNREACHABLE_BASELINE` (shrink-only) in
  `tests/compliance/test_module_reachability.py:107`.
- **Exercised only by** `tests/services/test_contract_enforcement.py`, which
  `Repo.mk:169` lists in `repo-test-fast`. `build_graph_sync_packet` has no
  caller anywhere under `app/`; `tests/contracts/tier2/test_empty_converge_contract.py:215-216`
  asserts that.

### References

| Path:line | Classification | Reference |
|---|---|---|
| `Repo.mk:169` | tooling | tests/services/test_contract_enforcement.py \ |
| `TODO.md:111` | documentation | 'app/' and are covered by tests — 'contract_enforcement.py' (100%), |
| `app/services/contract_enforcement.py:13` | self | class ContractViolationError(RuntimeError): |
| `app/services/contract_enforcement.py:57` | self | def enforce_transport_packet( |
| `app/services/contract_enforcement.py:64` | self | raise ContractViolationError(f"Expected a TransportPacket, got {type(packet).__name__}") |
| `app/services/contract_enforcement.py:71` | self | raise ContractViolationError( |
| `app/services/contract_enforcement.py:77` | self | raise ContractViolationError( |
| `app/services/contract_enforcement.py:85` | self | raise ContractViolationError( |
| `app/services/contract_enforcement.py:93` | self | def build_graph_sync_packet( |
| `app/services/contract_enforcement.py:110` | self | enforce_transport_packet(packet, expected_type="graph_sync") |
| `app/services/contract_enforcement.py:114` | self | def build_schema_proposal_packet( |
| `app/services/contract_enforcement.py:131` | self | enforce_transport_packet(packet, expected_type="schema_proposal") |
| `app/services/contract_enforcement.py:135` | self | def build_enrich_result_packet( |
| `app/services/contract_enforcement.py:159` | self | enforce_transport_packet(packet, expected_type="enrich_result") |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:272` | documentation | ...quires only 'proposed_fields', 'app/services/contract_enforcement.py:53'). D8: a gap to close \| The handler pe... |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:290` | documentation | - 'app/services/contract_enforcement.py': add the binding fields to the 'schema-proposal' contract (line 53). |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:305` | documentation | ...handle_schema_proposal' only); 'app/services/contract_enforcement.py' (the 'schema-proposal' entry only); 'scr... |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:326` | documentation | and 'contract_enforcement.py' to Lane 3 alone. No write set intersects an open PR's files; |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/OVERLAP.md:26` | documentation | ...removes line 112 (and possibly 'app.services.contract_enforcement', line 111) \| **textual**: lines 111-113 are... |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/A_OUTCOME_FEEDBACK.md:90` | documentation | - 'contract_enforcement.py:33,49' lists it (that module is itself in 'UNREACHABLE_BASELINE'; Lane B/C context)... |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/A_OUTCOME_FEEDBACK.md:105` | documentation | \| 'contract_enforcement.py:30' \| — \| maps 'community_export' → 'community-export' (module is in 'UNREACHABLE_B... |
| `docs/campaigns/last-mile-11-30-26/lanes/EMPTY-CONVERGE.md:82` | documentation | - 'build_graph_sync_packet' has no caller. |
| `docs/gap-fixes-sdk-README.md:7` | documentation | instead of the custom 'PacketEnvelope' / 'ContractViolationError' from the original 'gap-fixes/'. |
| `docs/gap-fixes-sdk-README.md:21` | documentation | \| 'ContractViolationError' \| 'TransportIntegrityError', 'TransportValidationError' \| |
| `docs/gap-fixes-sdk-README.md:25` | documentation | \| 'build_graph_sync_packet()' \| 'create_transport_packet()' + 'derive()' \| |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:40` | documentation | - 'app/services/contract_enforcement.py' |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:49` | documentation | - 'tests/services/test_contract_enforcement.py' |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:80` | documentation | ...thon3 -m pytest --no-cov tests/services/test_contract_enforcement.py tests/contracts/test_config_env_contract.... |
| `tests/compliance/test_module_reachability.py:107` | test | "app.services.contract_enforcement", |
| `tests/contracts/tier2/test_empty_converge_contract.py:215` | test | # build_graph_sync_packet: defined, never called. |
| `tests/contracts/tier2/test_empty_converge_contract.py:216` | test | assert name != "build_graph_sync_packet", f"{path}:{call.lineno}" |
| `tests/services/test_contract_enforcement.py:5` | test (static import) | from app.services.contract_enforcement import ( |
| `tests/services/test_contract_enforcement.py:6` | test | ContractViolationError, |
| `tests/services/test_contract_enforcement.py:7` | test | build_enrich_result_packet, |
| `tests/services/test_contract_enforcement.py:8` | test | build_graph_sync_packet, |
| `tests/services/test_contract_enforcement.py:9` | test | build_schema_proposal_packet, |
| `tests/services/test_contract_enforcement.py:10` | test | enforce_transport_packet, |
| `tests/services/test_contract_enforcement.py:16` | test | with pytest.raises(ContractViolationError): |
| `tests/services/test_contract_enforcement.py:17` | test | enforce_transport_packet( |
| `tests/services/test_contract_enforcement.py:24` | test | """Action mismatch should raise ContractViolationError.""" |
| `tests/services/test_contract_enforcement.py:25` | test | pkt = build_graph_sync_packet( |
| `tests/services/test_contract_enforcement.py:30` | test | with pytest.raises(ContractViolationError, match="mismatch"): |
| `tests/services/test_contract_enforcement.py:31` | test | enforce_transport_packet(pkt, expected_type="enrich_request") |
| `tests/services/test_contract_enforcement.py:36` | test | pkt = build_graph_sync_packet( |
| `tests/services/test_contract_enforcement.py:41` | test | result = enforce_transport_packet(pkt, expected_type="graph_sync") |
| `tests/services/test_contract_enforcement.py:49` | test | pkt = build_schema_proposal_packet( |
| `tests/services/test_contract_enforcement.py:53` | test | result = enforce_transport_packet(pkt, expected_type="schema_proposal") |
| `tests/services/test_contract_enforcement.py:59` | test | pkt = build_enrich_result_packet( |
| `tests/services/test_contract_enforcement.py:66` | test | result = enforce_transport_packet(pkt, expected_type="enrich_result") |
| `tests/services/test_contract_enforcement.py:73` | test | pkt = build_graph_sync_packet( |
| `tests/services/test_contract_enforcement.py:79` | test | with pytest.raises(ContractViolationError, match="batch"): |
| `tests/services/test_contract_enforcement.py:80` | test | enforce_transport_packet(pkt, expected_type="graph_sync") |
| `tests/services/test_contract_enforcement.py:85` | test | pkt = build_graph_sync_packet( |
| `tests/services/test_contract_enforcement.py:90` | test | with pytest.raises(ContractViolationError, match="not in the allowed set"): |
| `tests/services/test_contract_enforcement.py:91` | test | enforce_transport_packet(pkt, expected_type="unknown_type") |

---

## Cross-cutting facts

| Fact | `graph_sync_client` | `schema_promotion_worker` | `contract_enforcement` |
|---|---|---|---|
| Direct static importers (`app/`, `scripts/`, `tools/`) | 0 | 1 (`app/services/workers/__init__.py:16`) | 0 |
| Dynamic importers | 0 | 0 | 0 |
| Loaded by `import app.main` | no | **yes** | no |
| Constructed / called at runtime | no | no (G08) | no |
| Reachability declaration | `STAGED_ARTIFACTS` | none (reachable) | `UNREACHABLE_BASELINE` |
| Named in `AGENTS.md` C-13 | yes (`AGENTS.md:178`) | no | no |
| Entry points, Docker, compose, CI workflows | none | none | none |

None of these facts is a decision. Retiring `graph_sync_client` touches the C-13
lockstep set and `tools/verify_contracts.py`; retiring the worker touches two
package `__init__` exports and three tests; retiring `contract_enforcement`
shrinks `UNREACHABLE_BASELINE` and removes one test file. Those consequences are
listed for OD-10, not acted on here.
