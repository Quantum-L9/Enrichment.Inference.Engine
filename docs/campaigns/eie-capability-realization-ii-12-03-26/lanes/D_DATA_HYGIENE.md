# Lane D — data hygiene: inventory (D1) and paired-test specification (D2)

Lane R2-AD · baseline EIE `main` `1a639d173e5815e9d55bbf76c4cb07e2225eb298` (tree `08714690`) · authority `l9.projection/coding-agent-execution@1`, bundle `@acbd296b0714` at `.github` `95015fcb` · labels O (observed), I (inferred), U (unknown).

## 0. Verdict

| Candidate | Disposition | Smallest delta |
|---|---|---|
| **D-1** `app/agents/data_hygiene.py` (`DataHygieneAgent`) | **retire**. Every implemented check has an earlier active owner, or belongs to the consumer, except one. That one (an email format check) cannot live in shared code without naming a domain field. The module is an autonomous-agent surface, which is out of scope. | Delete 1 module, 1 test class and 1 baseline entry (§5.1) |
| **D-2** a format (syntactic) check for declared string fields, such as an email | **blocked** on a contract decision. The shared grammar (`spec_types.py`) has no format keyword, and adding one is a new domain-spec key (a contract shape change). D01/D02 are specified, with thresholds, so D3 can decide. | Specified, not admitted (§5.2) |
| **D-3** MCP tool `data_hygiene` contract drift | **blocked** (CTO-QUESTION). The tool contract says "CRM data quality assessment … fill rate analysis, duplicate risk", but the tool dispatches to `enrich` with `approval_mode: autonomous`. The agent and MCP surface is excluded from this campaign. | none in this campaign; routed in [OVERLAP.md](../OVERLAP.md) §4 |
| **D-4** completeness, freshness, deduplication and conflict handling | **no-op**. Active owners exist (§2). Their behavior is pinned as D03-D05 regression witnesses. | none |

## 1. Inventory: `app/agents/data_hygiene.py` (163 lines)

| Symbol | Line | Content | Label |
|---|---|---|---|
| `HygieneAction` dataclass | 21 | `record_id`, `action_type` (comment: enrich, deduplicate, archive, validate, merge), `priority`, `description`, `affected_fields` | O |
| `HygieneReport` dataclass | 32 | `total_records`, `quality_score`, `actions`, `summary` | O |
| `DataHygieneAgent.assess(records, domain="company")` | 44 | The docstring lists five checks: completeness, freshness, validity, duplicates, enrichment opportunity. It computes `quality_score` as the mean required-field fill rate. | O |
| `DataHygieneAgent._assess_record` | 87 | Three implemented checks (c1, c3, c4 below) | O |
| `DataHygieneAgent._get_required_fields(domain)` | 140 | Hard-coded field lists for `company`, `contact` and `opportunity`. Any other domain gets `[]`. | O |

Every check, documented or implemented:

| # | Check | Where | Implemented? | Behavior | Label |
|---|---|---|---|---|---|
| c1 | Completeness: required field missing (`None` or `""`) | 98-108 | yes | Emits `enrich`, priority `high` when more than 3 are missing, else `medium` | O |
| c2 | Quality score: mean fill rate of required fields | 74-78 | yes | 0.0 for an empty batch; per-domain hard-coded lists | O |
| c3 | Validity: `contact_email` is present and has no `@` | 112-121 | yes (email only; no phone or URL despite the docstring) | Emits `validate`, priority `high` | O |
| c4 | Freshness: `last_enriched_at` is absent | 125-134 | yes (absence only; no age threshold) | Emits `enrich`, priority `medium` | O |
| c5 | Duplicates | docstring line 55 | **no** | No code path emits `deduplicate` or `merge` | O |
| c6 | Enrichment opportunity | docstring line 56 | only as c1 and c4 | none beyond c1 and c4 | O |
| c7 | `archive` action type | comment line 25 | **no** | never emitted | O |

Callers, references and roots:

| Location | Kind | Content | Label |
|---|---|---|---|
| under `app/` | runtime | **no importer** (`UNREACHABLE_BASELINE` line 105) | O |
| `tests/test_agents.py:11, 195-247` | test | `TestDataHygiene`, 5 cases, all pass at `1a639d17` | O |
| `tests/compliance/test_module_reachability.py:105` | baseline | `"app.agents.data_hygiene"` | O |
| `app/agents/mcp_server.py:82-84, 277` | **different symbol** | MCP tool **named** `data_hygiene`; `_call_tool` maps it to chassis action `enrich`. It never imports `DataHygieneAgent`. | O |
| `docs/contracts/agents/tool-schemas/data-hygiene.schema.json`, `_index.yaml:33`, `docs/contracts/agents/README.md:19`, `docs/contracts/README.md:47`, `docs/contracts/node.constitution.yaml:176-179` | contracts (the tool, not the class) | `x-mcp-action: enrich`; `mutation_class: enrich_only`; `approval_mode: autonomous` | O |
| `tests/contracts/test_agent_tool_contracts.py:26`, `test_mcp_server_alignment.py:45`, `tier2/test_enforcement_authority.py:57`, `tests/test_agents.py:34` | tests (the tool name) | pin the tool's schema, action and authority; unaffected by D-1 | O |
| `reports/SYSTEM-BRIEF-DomainEnrichment-Architecture-AI.md:32` | historical report | lists `data_hygiene` under `app/agents/` | O |
| `scripts/`, `tools/`, `chassis/`, `infra/`, `Makefile`, `Repo.mk`, `pyproject.toml`, `.github/**`, `config/**` | operator roots and config | **no reference** | O |
| `#502` `Repo.mk` | open PR | names `tests/test_agents.py` literally (the file stays; only a class is removed) | O |
| `MCPServer` | runtime root of the tool | constructed by nothing under `app/`; not served at startup, although `node.constitution.yaml` says `ingress.mcp.enabled: true` | O |

## 2. Each check mapped to its earliest existing owner

Kinds of check:
- **SYN**: syntactic normalization or format;
- **SEM**: semantic validation against a declaration;
- **CON**: conflict handling;
- **DUP**: deduplication;
- **CC**: consumer-owned correction.

| # | Kind | Earliest existing owner (active) | Coverage versus the agent | Label |
|---|---|---|---|---|
| c1 completeness | SEM (gap detection) | **Inference/readiness**: CEG `entity_health` `critical_gaps` / `enrichment_targets`, read by the sweep (`enrichment_sweep.Readiness`, `:262`; `targets_for`, `:435`). **Planning**: the request's `required_fields` / spec `field_thresholds` → `MetaPromptPlanner.plan_pass` (`convergence_controller.py:316, 427`). | Superset: cartridge-declared rather than hard-coded, node-bound and tenant-bound. The agent's hard-coded `company_*` / `contact_*` names break "shared code names no tenant, domain, node or field" (`enrichment-sweep.md` §1). | O |
| c2 quality score | SEM (aggregate) | CEG `readiness_score`, `grade` and `gate_completeness` (`Readiness`); discovery fill rate `crm_field_scanner.CRMField.fill_rate` (`crm_field_scanner.py:73`, used by `domain_spec_workflow.py:622-661`) | Superset | O |
| c3 email has `@` | SYN | **None in the shared grammar.** `spec_types` checkers cover type, enum and ISO date / datetime / duration only (`spec_types.py:232-290`). `validation_engine.validate_response` strips and truncates strings (4096) when there is no schema. A declared `string` accepts any string. | **Gap**, but filling it in shared code means naming a field or adding a declaration keyword (D-2) | O |
| c4 never enriched | SEM (freshness) | **Consumer**: the consumer selects sweep candidates (`enrichment-sweep.md` §1). **Inference**: CEG readiness gaps. **Evidence**: `ValueState.STALE` (`feature_evidence.py:39`). **Consumer correction**: `decide_apply` → `REJECT_STALE` (`evidence_odoo_mapping.py:46`). | Owned. The agent reads a CRM column (`last_enriched_at`) that no cartridge declares. | O |
| c5 duplicates (unimplemented) | DUP | **Record duplicates**: the consumer CRM (Odoo merge under human review); EIE writes nothing to the consumer (`enrichment-sweep.md` §1). **Value duplicates**: `validation_engine._dedup` (`:352`), list members. **Evidence duplicates**: graph-return `intake_key` and `unchanged_fact` (Lane A §2); sweep and converge idempotency keys. | Owned per level. A record-merge recommendation is CC. | O |
| c6 opportunity | SEM | c1 + c4 owners | Owned | O |
| — conflicting values (not in the agent) | CON | `consensus_engine.synthesize` and field scores (`consensus_engine.py:110-243`); `ValueState.CONFLICTING`; graph-return `kept_stronger_value` / `outranked` | n/a | O |

Active guards that a new hygiene check must be compared against first:

| Guard | Location | Effect | Label |
|---|---|---|---|
| Request admission | `convergence_controller._admitted_entity` (`:1070`) | An off-type declared request value is held as `None` (never a fact); logs `typed_state_entry_refused` | O |
| Per-origin typed entries | `_typed_entries` (`:1092`), `_type_defect` (`:1083`) → `spec_types.value_defects` (`:339`) | Every origin (request, provider, inference, graph) is checked against the node's declarations | O |
| Provider response | `validation_engine.validate_response` (`:53`) | Schema coercion; a failure is skipped, never kept; confidence normalized to [0, 1] | O |
| Inference admission | `InferenceBridge(admit=_admission(declarations))` (`:280-286`) | A derived value must satisfy its declaration before it feeds another rule | O |
| Graph-return intake | Lane A §2 | `cross_tenant`, `below_threshold`, `field_not_in_schema`, `type_mismatch`, `unchanged_fact` | O |
| Sweep candidate | `enrichment_sweep._candidate` (`:219`) | `invalid_candidate` / `invalid_entity_id` / `invalid_entity` | O |
| v2.1 observations | `converge_request_v2._observations` (`:290`) | Validated against the cartridge; evidence only, never body; nothing defaulted | O |
| Consumer apply | `evidence_odoo_mapping.decide_apply` (`:138`), operator root `tools/payload_contract_compiler.py` | `proposal_only`, `merge_not_overwrite`, review; reject unlisted / kind mismatch / stale / human precedence / overwrite. Applied in the consumer. | O |

## 3. Eight-stage traces

| Stage | D-1 agent | D-2 format check | D-3 MCP tool | D-4 owners |
|---|---|---|---|---|
| Intent | assess CRM batch quality; recommend actions | refuse a declared string that violates its declared format | expose hygiene to MCP agents | gap, freshness, dedup and conflict handling |
| Implementation | `data_hygiene.py:41-163` (O) | none (O) | `mcp_server.py:82, 277` (O) | §2 (O) |
| Caller | none under `app/`; tests only (O) | n/a | `MCPServer` is constructed by nothing under `app/` (O) | converge, sweep, intake (O) |
| Config | none; hard-coded per-domain fields (O) | would be a cartridge declaration keyword such as `format: email` (I) | none (O) | cartridge declarations; sweep settings (O) |
| Contract | none; the tool contract describes a different behavior (O) | none today; would amend `EIE_NATIVE_DOMAIN_SPEC.md` / `EIE_NATIVE_YAML.md` and the shared grammar (I) | tool schema, constitution (O) | `graph_return_intake.md`, `enrichment-sweep.md`, converge v2 (O) |
| Persistence | none (O) | none (I) | none (O) | evidence and graph-return stores (O) |
| Consumer | none (O) | the admission boundary, then the consumer review (I) | MCP clients, if served (U) | the converge answer, sweep results, Odoo review (O) |
| Measurable outcome | none observable (I) | `invalid_admitted_fields` down, with `valid_admitted_fields` not down (D06) (U until measured) | n/a (O) | per-origin refusals in logs; per-field evidence (O) |

## 4. Historical findings

| Pack statement | Disposition | Label |
|---|---|---|
| `app/agents/data_hygiene.py` unreachable | **current** | O |
| Existing normalization, evidence admission and inference already perform the checks | **current** for c1, c2, c4, c5 and c6; **not current** for c3 (no syntactic format owner) | O |
| Realization I `EVIDENCE_DETAIL.md:12`: "MCP app/agents/mcp_server.py no startup serving found" | **current** (PHASE0 F9) | O |

## 5. Proposed deltas

### 5.1 D-1 retire

| Kind | Exact item |
|---|---|
| Delete | `app/agents/data_hygiene.py` (`HygieneAction`, `HygieneReport`, `DataHygieneAgent`) |
| Edit | `tests/test_agents.py`: remove the import (line 11) and `class TestDataHygiene` (lines 195-247, 5 tests). Keep the MCP tool-name assertion at line 34. |
| Edit | `tests/compliance/test_module_reachability.py`: remove `"app.agents.data_hygiene"` from `UNREACHABLE_BASELINE` (line 105) |
| Unchanged | the MCP tool `data_hygiene`, its schema, the constitution entry and its contract tests (D-3 is a separate decision) |
| Stores, migrations, config keys, fixtures | **none** |

Negative witnesses:
- the reachability tests stay green;
- `tests/contracts/test_mcp_server_alignment.py` and `test_agent_tool_contracts.py` stay green (they pin the tool, not the class);
- X04 holds: no agent runtime is activated.

Fallback: if the CTO prefers to keep a reference for the deferred agent initiative, the alternative is to leave the module and record it as `defer`. Its baseline entry then stays.

### 5.2 D-2 (blocked; specified only)

If D3 admits it, the minimal delta would be:

| Kind | Exact item |
|---|---|
| Grammar | `app/engines/spec_types.py`: an optional `format` key on scalar `string` declarations, with a closed set (`email`, `uri`) validated in `_validate_scalar_declaration` (`:121`); a `_check_format` used by `_check_string` (`:232`) |
| Contract | `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` and `EIE_NATIVE_YAML.md`: document `format`; `EIE_NATIVE_VERSION_POLICY.md`: additive minor |
| Owners reused | `_admitted_entity`, `_typed_entries`, `_apply_graph_targets` and the `InferenceBridge` admit callback pick it up through `value_defects`; no new call site |
| Fixtures | a cartridge declaring `contact_email: {type: string, format: email}` |
| Not touched | the consumer's data. A refused value is held as `None` and is never rewritten (observed facts are preserved in evidence). |

Why it is blocked:
- it changes the domain-spec contract and the shared grammar that Lane B's admission work also reads;
- CEG and the consumer must accept or ignore the new key;
- Gate, CEG and the cartridge publication path (Realization I schema publication, X01) are affected.

That is a cross-lane, contract-touching decision. It is a CTO-QUESTION at D3, not a lane-local choice.

### 5.3 D-3, D-4

No change in this campaign.

## 6. Paired-test specifications (D2; frozen before any candidate result)

Common frame:

| Item | Frozen value |
|---|---|
| Baseline SHA | `1a639d173e5815e9d55bbf76c4cb07e2225eb298` |
| Candidate SHA | the admitted D4 head |
| Provider | deterministic double; scripted per-field replies; **0 paid calls**; call counts recorded |
| Persistence | disposable PostgreSQL for the evidence and graph-return arms; none otherwise |
| Cartridges | `acme` v1: `name:string`, `contact_email:string`, `employees:int`, `region:enum[na,eu]`, `founded:date`. The D-2 arm additionally declares `contact_email.format: email`. `other`: a disjoint cartridge. |
| Fixture corpus | 40 entities: 20 "clean" (every value valid) and 20 "dirty": 5 off-type `employees` ("many"), 5 off-enum `region` ("apac"), 5 malformed `contact_email` ("sales.acme.com"), 5 valid-but-unusual values (`employees: 0`, `name: "Bücher GmbH & Co. KG"`, `contact_email: "o'brien+ops@xn--bcher-kva.example"`, `founded: "1900-01-01"`, a 4096-character `name`). A case variant such as `region: "EU"` is off-enum, so it belongs to the dirty set, not this one. |
| Oracle | per-entity, per-field expected state: `admitted`, `refused(<defect>)` or `held_none`, written before any candidate run |
| Metrics | `valid_admitted_fields`, `invalid_admitted_fields`, `false_rejections` (oracle-valid values refused), `rewritten_observed_values` (an admitted value differing from the observed input, excluding declared coercion), `provider_calls`, cross-tenant leaks |

| ID | Witness | Oracle / threshold (frozen) |
|---|---|---|
| **D01** | Dirty request values, provider replies and graph-return seeds for `employees`, `region` (and, in the D-2 arm, `contact_email`) | Each is refused at its existing owner: `_admitted_entity` (held `None`), `validate_response` (skipped), `_apply_graph_targets` (`type_mismatch`). For the off-type `employees` and off-enum `region` cases, `invalid_admitted_fields = 0` in both arms. The 5 malformed emails are counted separately as `invalid_admitted_emails`: the baseline is expected to admit them (`invalid_admitted_emails(B) = 5`, the measured gap; record the actual count), and the D-2 arm must admit none (`invalid_admitted_emails(C) = 0`). |
| **D02** | The 5 valid-but-unusual values | `false_rejections = 0` in both arms; every one is `admitted` unchanged (`rewritten_observed_values = 0`) |
| **D03** | The same field observed twice with different values (provider variations 0.70/0.75), plus a graph seed at 0.60 and an echo of an existing fact | Consensus picks per `synthesize`; the graph seed ends `kept_stronger_value` or `outranked` per Lane A; the echo ends `rejected(unchanged_fact)`; evidence states unchanged from baseline (byte-equal per-field evidence in the v2 answer) |
| **D04** | An observed `contact_email` the consumer marked human-edited, plus a proposal differing from it | EIE output is a proposal only. `decide_apply` returns `reject_human_precedence` or `propose_review` per the mapping, never a write. Writeback calls = **0**. The observed input is preserved verbatim in evidence. |
| **D05** | An `acme` entity with an `other` field name and unit; a seed naming `tenant:"other"`; `employees: "12 people"` | `cross_tenant` refused; the undeclared field is not admitted; the unit-bearing string is refused as `int` (no unit parsing, no coercion); `other` state untouched |
| **D06** | Paired arms on the full 40-entity corpus: baseline versus the D-2 candidate | **Admit D-2 only if all hold:** `invalid_admitted_fields(C) ≤ invalid_admitted_fields(B) − 5` (all 5 malformed emails refused); `false_rejections(C) = 0`; `valid_admitted_fields(C) ≥ valid_admitted_fields(B)` (a refused malformed email may be replaced by a valid provider value); `provider_calls(C) ≤ provider_calls(B)`; `rewritten_observed_values(C) = 0`. For D-1 (retire), D06 is satisfied by X05: deleting the agent changes no metric (every delta 0). |

## 7. Residuals

- Whether any MCP client was ever served `data_hygiene` in a deployment is unknown. No startup path exists at `1a639d17`. (U)
- Odoo-side hygiene (record merge, stale-record policy) belongs to IB-Odoo_19 and was not inspected. Only EIE's apply-policy model was read. (O for the scope)
