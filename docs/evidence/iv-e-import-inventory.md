# IV-E Import Inventory — Evidence for OD-10

This document is **evidence for OD-10** and **changes nothing**. It inventories
every reference to three modules that exist under `app/` but are not part of the
live startup path. It deletes, retires, moves and edits nothing — the three
modules and their tests are left exactly as found.

The three inventoried modules are:

| Dotted module | File | Reachability status |
|---|---|---|
| `app.engines.graph_sync_client` | `app/engines/graph_sync_client.py` | `STAGED_ARTIFACTS` (EIE-006): C-13 transport-contract surface whose methods have no caller; `app/engines/packet_router.py` is the live EIE → Gate → CEG egress. |
| `app.services.workers.schema_promotion_worker` | `app/services/workers/schema_promotion_worker.py` | Exported (reachable) via `app/services/workers/__init__.py` and re-exported via `app/services/__init__.py`, but never constructed or started (G08; `tests/unit/test_schema_evolution_holds.py`). |
| `app.services.contract_enforcement` | `app/services/contract_enforcement.py` | `UNREACHABLE_BASELINE` in `tests/compliance/test_module_reachability.py`: no importer under `app/`. |

## Scan method

The inventory was produced by three read-only passes over the repository:

1. **Static imports (AST)** — every `*.py` under `app/`, `scripts/` and `tools/`
   was parsed with `ast`; `ast.Import` and `ast.ImportFrom` edges were collected
   (relative imports resolved against the importer). Result: `graph_sync_client`
   and `contract_enforcement` have **no static importer**;
   `schema_promotion_worker` has exactly one — its package initializer
   `app/services/workers/__init__.py` re-exports it, and
   `app/services/__init__.py` re-exports the `workers` package. This is
   independently enforced by `tests/compliance/test_module_reachability.py`
   (`graph_sync_client` is `STAGED_ARTIFACTS`, `contract_enforcement` is
   `UNREACHABLE_BASELINE`, and `schema_promotion_worker` is reachable, hence in
   neither list).
2. **Dynamic imports** — `importlib.import_module(...)` and `__import__(...)`
   with a string argument were collected. The repository uses `importlib` (for
   example `app/services/crm/odoo_client.py` imports `xmlrpc.client`, and
   several tests use `importlib.util.spec_from_file_location` for seam harnesses),
   but **none of those call sites names any of the three modules**.
3. **String / packaging / docs / Docker / compose** — an exact-string search for
   `graph_sync_client`, `schema_promotion_worker` and `contract_enforcement` across
   every text file, plus the packaged-file manifest `pyproject.toml` (no
   `[project.scripts]` / console entry points exist) and the generated
   `domain_enrichment_api.egg-info/SOURCES.txt`.

Absent by inspection: `Dockerfile`, `Dockerfile.prod`, `docker-compose.yml`,
`docker-compose.prod.yml`, `.dockerignore`, `.github/workflows/`, `scripts/`,
`infra/`, and `.env*` contain **no reference** to any of the three modules, and
no `deploy/` directory exists.

## Classification key

Each reference is classified as one of:

- **runtime** — a reference inside `app/` that executes (an import, a live
  string such as a logger name or log message). There are no runtime references
  to the three modules *from outside* each module; the only runtime references
  are self-references inside the module files.
- **comment** — a reference inside an `app/` source file that never executes
  (Python comment or docstring).
- **test** — a reference inside `tests/`.
- **tooling** — a reference inside `tools/` or packaging metadata.
- **documentation** — a reference in `docs/`, `AGENTS.md`, `CLAUDE.md`,
  `TODO.md`, `workflow_state.md`, `reports/`, or `config/contracts/`.

---

## 1. `app.engines.graph_sync_client`

### References

| Path:line | Classification | Kind | Reference |
|---|---|---|---|
| `app/engines/graph_sync_client.py:31` | runtime | self (logger name) | `structlog.get_logger("graph_sync_client")` |
| `app/services/gate_client.py:122` | comment | code comment | `# safe_float, as app/engines/graph_sync_client.py already calls it` |
| `app/engines/orchestration_layer.py:99` | comment | code comment | `# GraphSyncClient constructed in register() ...` |
| `app/engines/orchestration_layer.py:104` | comment | code comment | `# ... graph_sync_client.py itself stays as a declared staged artifact` |
| `tools/verify_contracts.py:162` | tooling | string (critical-file list) | `"app/engines/graph_sync_client.py"` |
| `tools/l9_enrichment_manifest.yaml:50` | tooling | manifest entry | `path: app/engines/graph_sync_client.py` |
| `domain_enrichment_api.egg-info/SOURCES.txt:35` | tooling | packaging manifest | `app/engines/graph_sync_client.py` |
| `tests/compliance/test_architecture.py:18` | test | active-bundle path | `REPO_ROOT / "app" / "engines" / "graph_sync_client.py"` |
| `tests/compliance/test_import_resolution.py:17` | test | active-bundle path | `REPO_ROOT / "app" / "engines" / "graph_sync_client.py"` |
| `tests/compliance/test_banned_patterns.py:18` | test | active-bundle path | `REPO_ROOT / "app" / "engines" / "graph_sync_client.py"` |
| `tests/compliance/test_module_reachability.py:71` | test | `STAGED_ARTIFACTS` key | `"app.engines.graph_sync_client"` |
| `tests/contracts/tier2/test_empty_converge_contract.py:227` | test | string assertion | `assert keyword_senders <= {"app.engines.graph_sync_client"}` |
| `tests/contracts/tier2/test_empty_converge_contract.py:228` | test | string assertion | `assert "app.engines.graph_sync_client" in STAGED_ARTIFACTS` |
| `tests/unit/test_orchestration_layer.py:36` | test | comment | `# EIE-006: no GraphSyncClient patch — register() no longer constructs one` |
| `tests/unit/test_orchestration_layer.py:55` | test | string assertion | `assert not hasattr(orchestration_layer, "GraphSyncClient")` |
| `AGENTS.md:42` | documentation | ownership table | `app/engines/graph_sync_client.py` — Gate transport contract |
| `AGENTS.md:83` | documentation | ownership table | `app/engines/graph_sync_client.py` — Platform team, T4+ |
| `AGENTS.md:178` | documentation | C-13 | transport contract lockstep set |
| `CLAUDE.md:53` | documentation | reality table | no reachable method; `packet_router.py` is the live egress |
| `CLAUDE.md:62` | documentation | staged list | `app.engines.graph_sync_client` (above) |
| `docs/CLAUDE.md:52` | documentation | reality table | no reachable method; `packet_router.py` is the live egress |
| `docs/INVARIANTS.md:57` | documentation | list item | `app/engines/graph_sync_client.py` |
| `docs/ARCHITECTURE.md:55` | documentation | ASCII diagram | `graph_sync_client.py (Gate transport)` |
| `docs/ARCHITECTURE.md:130` | documentation | bullet | contract surface, **not** a live path |
| `docs/ARCHITECTURE.md:138` | documentation | note | has no reachable method; staged artifact |
| `docs/ARCHITECTURE.md:168` | documentation | ownership table | Platform / T4 |
| `docs/REPO_MAP.md:72` | documentation | table | Gate transport client, T4 |
| `docs/REPO_MAP.md:116` | documentation | table | Gate-only outbound transport, no raw peer HTTP |
| `docs/FILE_INDEX_FOR_AGENTS.md:83` | documentation | list item | `app/engines/graph_sync_client.py` |
| `docs/AI_AGENT_REVIEW_CHECKLIST.md:45` | documentation | C-13 checklist | active transport bundle drift |
| `docs/contracts/dependencies/constellation-gate.yaml:4` | documentation | YAML comment | dependency source list |
| `docs/contracts/dependencies/constellation-gate.yaml:84` | documentation | contract entry | `source_file: app/engines/graph_sync_client.py` |
| `docs/AUDIT-2026-03-31.md:43` | documentation | ASCII tree | `graph_sync_client.py ← Pushes enriched data to Neo4j` |
| `docs/AUDIT-2026-03-31.md:187` | documentation | ASCII tree | `graph_sync_client → Neo4j (KGE layer)` |
| `docs/AUDIT-2026-03-31.md:376` | documentation | heading | `### Graph Sync (graph_sync_client.py)` |
| `docs/AUDIT-2026-03-31.md:505` | documentation | table | `EIE → Neo4j ... Wired (env-dependent)` (historical) |
| `docs/adr/ADR-011-side-effect-coordinator.md:8` | documentation | class name | `GraphSyncClient + PacketRouter` |
| `docs/adr/ADR-011-side-effect-coordinator.md:20` | documentation | class name | `GraphSyncClient remains for outcome feedback only` |
| `docs/gap-fixes-sdk-README.md:26` | documentation | class name | `GraphSyncClient HTTP calls → GateClient.send_to_gate()` |
| `docs/campaigns/last-mile-11-30-26/lanes/L5-D-sync-ack.md:9` | documentation | list | C-13 lockstep file list |
| `docs/campaigns/last-mile-11-30-26/lanes/EMPTY-CONVERGE.md:83` | documentation | prose | the one `action="sync"` is in `app.engines.graph_sync_client` |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/OVERLAP.md:31` | documentation | prose | C-13 transport lockstep set |
| `docs/campaigns/eie-capability-realization-12-02-26/EVIDENCE_DETAIL.md:13` | documentation | prose | dormant alternative to `packet_router.py` |
| `docs/campaigns/eie-capability-realization-12-02-26/AUDIT.md:62` | documentation | prose | competes with packet router; do not introduce another writer |
| `docs/campaigns/eie-ceg-gate/A1_CONTRACT_MATRIX.md:55` | documentation | class name | `GraphSyncClient is dead code` |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:34` | documentation | list item | `app/engines/graph_sync_client.py` |
| `workflow_state.md:78` | documentation | bullet | names it as active egress (stale) |
| `config/contracts/repository_contract_pairs.yaml:91` | documentation | config (class name) | `GraphSyncClient packet action must be a CEG-owned Gate action` |

### Runtime-reachability summary

- **No static importer** under `app/`, `scripts/` or `tools/`.
- **No dynamic importer** (`importlib.import_module` / `__import__`).
- The only in-`app/` references are comments and one self logger name; nothing
  constructs `GraphSyncClient` (`tests/unit/test_orchestration_layer.py:55`
  asserts `orchestration_layer` no longer has it).
- Declared in `STAGED_ARTIFACTS`; part of the C-13 contract surface but **not**
  a live path. Runtime reachability: **none (staged)**.

---

## 2. `app.services.workers.schema_promotion_worker`

Exported with **no startup**: the module is reachable (its package initializer
imports it), but nothing under `app/` or `scripts/` constructs or starts
`SchemaPromotionWorker` — pinned by G08
(`tests/unit/test_schema_evolution_holds.py::test_promotion_worker_is_not_started_by_the_application`).

### References

| Path:line | Classification | Kind | Reference |
|---|---|---|---|
| `app/services/workers/schema_promotion_worker.py:2` | runtime | self (module docstring) | `schema_promotion_worker.py` |
| `app/services/workers/schema_promotion_worker.py:45` | runtime | self (class definition) | `class SchemaPromotionWorker:` |
| `app/services/workers/schema_promotion_worker.py:87` | runtime | self (log message) | `"schema_promotion_worker_started"` |
| `app/services/workers/schema_promotion_worker.py:114` | runtime | self (log message) | `"schema_promotion_worker_cancelled"` |
| `app/services/workers/__init__.py:4` | comment | package docstring | `- SchemaPromotionWorker: Auto-promotes discovered schema fields` |
| `app/services/workers/__init__.py:16` | runtime | static import (export) | `from .schema_promotion_worker import SchemaPromotionWorker` |
| `app/services/workers/__init__.py:19` | runtime | `__all__` entry | `"SchemaPromotionWorker"` |
| `app/services/__init__.py:59` | runtime | re-export | `from .workers import SchemaPromotionWorker` |
| `app/services/__init__.py:113` | runtime | `__all__` entry | `"SchemaPromotionWorker"` |
| `domain_enrichment_api.egg-info/SOURCES.txt:147` | tooling | packaging manifest | `app/services/workers/schema_promotion_worker.py` |
| `Repo.mk:173` | tooling | build recipe (test-file path) | `tests/services/test_schema_promotion_worker.py` |
| `tests/services/test_schema_promotion_worker.py:13` | test | static import | `from app.services.workers.schema_promotion_worker import (…)` |
| `tests/services/test_schema_promotion_worker.py:22` | test | helper (class name) | `def _worker(kb_root: Path) -> SchemaPromotionWorker:` |
| `tests/unit/test_schema_evolution_holds.py:6` | test | docstring (class name) | `SchemaPromotionWorker` — G08 witness |
| `tests/unit/test_schema_evolution_holds.py:35` | test | static import | `from app.services.workers.schema_promotion_worker import (…)` |
| `tests/unit/test_schema_evolution_holds.py:100` | test | instantiation | `worker = SchemaPromotionWorker(…)` |
| `tests/unit/test_schema_evolution_holds.py:152` | test | G08 no-start scan | self-exempt path `app/services/workers/schema_promotion_worker.py` |
| `tests/unit/test_schema_evolution_holds.py:154` | test | G08 no-start scan | `re.search(r"\bSchemaPromotionWorker\s*\(", …)` |
| `tests/contracts/tier2/test_convergence_signals_contract.py:92` | test | docstring (class name) | `SchemaPromotionWorker must instantiate with Settings.` |
| `tests/contracts/tier2/test_convergence_signals_contract.py:96` | test | static import | `from app.services.workers import SchemaPromotionWorker` |
| `tests/contracts/tier2/test_convergence_signals_contract.py:101` | test | instantiation | `worker = SchemaPromotionWorker(…)` |
| `tests/contracts/tier2/test_convergence_signals_contract.py:110` | test | assertion | `assert hasattr(workers, "SchemaPromotionWorker")` |
| `docs/runbooks/native-domain-publication.md:139` | documentation | table (HOLD) | `app/services/workers/schema_promotion_worker.py::SchemaPromotionWorker` |
| `docs/runbooks/native-domain-publication.md:145` | documentation | prose | drives `SchemaPromotionWorker` against a temp KB root (G08 pin) |
| `docs/campaigns/eie-capability-realization-12-02-26/AUDIT.md:52` | documentation | prose | `schema_promotion_worker` writes mutable KB schema; held outside the effective-spec chain |
| `docs/campaigns/eie-capability-realization-12-02-26/EVIDENCE_DETAIL.md:20` | documentation | prose | `schema_promotion_worker.py` exported but no startup |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:72` | documentation | table | exported, no startup; no constructor call in `app/` |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:151` | documentation | table | `tests/services/test_schema_promotion_worker.py` (Lane 3 test list) |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:263` | documentation | prose | `SchemaPromotionWorker` is never enabled |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:273` | documentation | table | `SchemaPromotionWorker` has no startup (D8/G08) |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:305` | documentation | prose | `app/services/workers/schema_promotion_worker.py` (never enabled) |
| `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:12` | documentation | bullet | `SchemaPromotionWorker` is never enabled |
| `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:35` | documentation | bullet | G08: `SchemaPromotionWorker` leaves the effective native root untouched |
| `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:61` | documentation | prose | no change made to `app/services/workers/schema_promotion_worker.py` |

### Runtime-reachability summary

- **One static importer**: `app/services/workers/__init__.py:16` re-exports
  `SchemaPromotionWorker`; `app/services/__init__.py:59` re-exports the `workers`
  package. The module is **reachable**, so it is neither `STAGED_ARTIFACTS` nor
  `UNREACHABLE_BASELINE`.
- **No dynamic importer** (`importlib.import_module` / `__import__`).
- **No startup**: no `SchemaPromotionWorker(` constructor call under `app/` or
  `scripts/` — pinned by G08
  (`tests/unit/test_schema_evolution_holds.py::test_promotion_worker_is_not_started_by_the_application`).
  Runtime reachability: **exported, never started**.

---

## 3. `app.services.contract_enforcement`

`TransportPacket` contract enforcement helpers for Gate-routed packets. The
module is in `UNREACHABLE_BASELINE`
(`tests/compliance/test_module_reachability.py:107`): nothing under `app/`
imports it; its symbols are exercised only by dedicated tests.

### References

| Path:line | Classification | Kind | Reference |
|---|---|---|---|
| `app/services/contract_enforcement.py:13` | runtime | self (class definition) | `class ContractViolationError(RuntimeError):` |
| `app/services/contract_enforcement.py:57` | runtime | self (function definition) | `def enforce_transport_packet(` |
| `app/services/contract_enforcement.py:93` | runtime | self (function definition) | `def build_graph_sync_packet(` |
| `app/services/contract_enforcement.py:114` | runtime | self (function definition) | `def build_schema_proposal_packet(` |
| `app/services/contract_enforcement.py:135` | runtime | self (function definition) | `def build_enrich_result_packet(` |
| `domain_enrichment_api.egg-info/SOURCES.txt:96` | tooling | packaging manifest | `app/services/contract_enforcement.py` |
| `Repo.mk:169` | tooling | build recipe (test-file path) | `tests/services/test_contract_enforcement.py` |
| `tests/compliance/test_module_reachability.py:107` | test | `UNREACHABLE_BASELINE` entry | `"app.services.contract_enforcement"` |
| `tests/services/test_contract_enforcement.py:5` | test | static import | `from app.services.contract_enforcement import (…)` |
| `tests/contracts/tier2/test_empty_converge_contract.py:215` | test | string assertion | `build_graph_sync_packet: defined, never called` |
| `tests/contracts/tier2/test_empty_converge_contract.py:216` | test | string assertion | `assert name != "build_graph_sync_packet"` |
| `TODO.md:111` | documentation | prose | `contract_enforcement.py` (100% covered), no runtime caller |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:40` | documentation | file list | `app/services/contract_enforcement.py` |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:49` | documentation | file list | `tests/services/test_contract_enforcement.py` |
| `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:80` | documentation | command | `pytest … tests/services/test_contract_enforcement.py …` |
| `docs/gap-fixes-sdk-README.md:7` | documentation | symbol name (gap-fixes original) | `ContractViolationError` |
| `docs/gap-fixes-sdk-README.md:21` | documentation | symbol name (mapping table) | `ContractViolationError` |
| `docs/gap-fixes-sdk-README.md:25` | documentation | symbol name (mapping table) | `build_graph_sync_packet()` |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:272` | documentation | table | packet contract requires only `proposed_fields` (`app/services/contract_enforcement.py:53`) |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:290` | documentation | bullet | add binding fields to the `schema-proposal` contract (`contract_enforcement.py`) |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:305` | documentation | prose | frozen write set `app/services/contract_enforcement.py` |
| `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:326` | documentation | prose | `contract_enforcement.py` belongs to Lane 3 alone |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/OVERLAP.md:26` | documentation | table | `app.services.contract_enforcement` (UNREACHABLE_BASELINE) |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/A_OUTCOME_FEEDBACK.md:90` | documentation | bullet | `contract_enforcement.py:33,49` lists the action (module in UNREACHABLE_BASELINE) |
| `docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/A_OUTCOME_FEEDBACK.md:105` | documentation | table | `contract_enforcement.py:30` maps `community_export` |
| `docs/campaigns/last-mile-11-30-26/lanes/EMPTY-CONVERGE.md:82` | documentation | bullet | `build_graph_sync_packet` has no caller |

### Runtime-reachability summary

- **No static importer** under `app/`, `scripts/` or `tools/`.
- **No dynamic importer**.
- Declared in `UNREACHABLE_BASELINE` (shrink-only), not `STAGED_ARTIFACTS`.
  Runtime reachability: **none (unreachable baseline)**.

---

## Cross-cutting conclusion

- **Static import edges:** zero for `graph_sync_client` and `contract_enforcement`;
  exactly one for `schema_promotion_worker` (`app/services/workers/__init__.py`,
  the package export), re-exported by `app/services/__init__.py`.
- **Dynamic import edges:** zero for all three modules (the repository's
  `importlib` uses never name them).
- **Declarations:** `graph_sync_client` is `STAGED_ARTIFACTS` (C-13 transport
  surface); `contract_enforcement` is `UNREACHABLE_BASELINE`;
  `schema_promotion_worker` is reachable and declared in neither list, because
  nothing constructs or starts it (G08).
- **Packaging:** `pyproject.toml` declares no console/entry-point scripts; the
  generated `domain_enrichment_api.egg-info/SOURCES.txt` lists each module file
  (setuptools package data, not an import edge). `Repo.mk` lists the two
  dedicated service test files in its test catalog.
- **Operator scripts** (`scripts/`, `tools/`): no references to
  `schema_promotion_worker` or `contract_enforcement`; the only hits for
  `graph_sync_client` remain `tools/verify_contracts.py` (a critical-file
  existence string) and `tools/l9_enrichment_manifest.yaml` (a contract manifest
  entry); neither imports it.
- **Docker / compose / deploy / infra / `.github/workflows`:** no references;
  no `deploy/` directory exists.
- **Tests:** `graph_sync_client` is referenced as a `STAGED_ARTIFACTS` key and by
  EIE-006 assertions that `orchestration_layer` constructs no `GraphSyncClient`;
  `schema_promotion_worker` is imported by its G08 witness and by its dedicated
  `tests/services/test_schema_promotion_worker.py`; `contract_enforcement` is
  referenced as an `UNREACHABLE_BASELINE` key and imported only by its dedicated
  `tests/services/test_contract_enforcement.py`.

The runtime-reachability facts are pinned in
`tests/compliance/test_iv_e_import_inventory.py`, which records any future
importer instead of failing opaquely.
