# Execution plan: gates, work units, dependency graph, CTO runbook

The pack is the spec. A CTO session runs it: it records the gates, launches the lane children with the briefs in
[lanes/](lanes/), audits, and integrates. No child decides anything a gate owns.

## 1. Gates (in order; each records its outcome before the next opens)

| Gate | Who answers | What it records | Opens |
|---|---|---|---|
| **G0: decisions** | Operator, through `cto_campaign.py --workspace <EIE> decide ask` then `decide answer`, one question per item | (a) Ledger entries for OD-1 … OD-20 with their verbatim quotes (OD-15 … OD-20 transcribed in full from the governed session, not from this pack's index). The caller chooses ledger ids (`decide ask --id`): start at the first id unused on `main` **and** on every open PR branch, `D15`. Never use `D14`. (b) **No UP question for UP-3 … UP-6:** they are resolved by OP entries (OD-18). UP-1 and UP-2 are rejected (OD-15); UP-8 is superseded (OD-16). (c) Confirm or drop CU entries OD-P2 and OD-P3. (d) Freeze [CONTRACTS.md](CONTRACTS.md) §1-§3, §5 at its pack checksum. | G1 |
| **G1: rebind** | CTO, read-only | (a) Re-fetch every SHA in [PHASE0_REBIND.md](PHASE0_REBIND.md) §1 and re-verify every §5 anchor in any file that moved. (b) Rebind every open EIE PR (head, base, mergeability); #531, #532, #534, #536 and #537 are merged as of `db2cf4bb`. (c) `git merge-tree --write-tree` of the planned EIE write set against each open PR's live head, for any shared file (AUDIT §4). (d) Odoo history deep enough to pin `Staging`. (e) Record the results in PHASE0_REBIND.md in the G1 PR. | G2 |
| **G2: write authorization** | Operator, one `decide` question **per repository per unit**. **Answered 2026-12-04 (OD-24)** for G2-GATE W2, G2-EIE W3, G2-EIE W5-S, G2-EIE IV rows 23–25 and G2-CEG W4-S; G2-ODOO deferred (OD-25). | The grants in §1a: **G2-GATE** (W2, including the W5-S rail registry), **G2-EIE** (W3, then W5-S), **G2-CEG** (W4-S, tests only). **G2-ODOO** (W1, with the UP-7 "Ask" items) is requested only after G3. An unanswered repository stays read-only. | The authorized units |
| **G3: mapping admission** | Operator, as domain owner, **after** the CEG CTO has answered the Louvain findings (BLOCKERS P-11, P-12) | UP-9 for the plasticos tenant spec: Facility `refnamespace: res.partner`, a `TRANSACTED_WITH` sync endpoint (`fromnode: Facility`, `tonode: Facility`) and the single proposed `observedfrom` key `{provider: odoo, fromobjecttype: res_partner, toobjecttype: res_partner, associationcategory: PLASTICOS_LOAD, associationtypeid: 1}`; the source and admission rule (closed loads, facility resolution, company, `is_private`); the pair identity; confirmation that "facility A delivered to facility B under a Plasticos transaction" fits `TRANSACTED_WITH`. Record the observed community-score consequence (ACCEPTANCE R13). | W4-M, W3-M, W5-P, then G2-ODOO |
| **G4: close** | CTO, then operator | Every acceptance row in [ACCEPTANCE.md](ACCEPTANCE.md) is PASS or BLOCKED with a named blocker and owner. PRs are green. The operator merges, under D10's standing rule or by explicit instruction. | — |

A refused or unanswered G3 does **not** stop W2, W3, W4-S or W5-S. They are built and proven on the synthetic test
tenant pattern. The plasticos-mapped proof (W4-M, W3-M, W5-P), W1 and production stay blocked (BLOCKERS D-1). Production
additionally waits on the withdrawal lifecycle (OD-16, BLOCKERS P-7).

## 1a. G2 write-authorization requests (exact repositories and paths)

Each grant names one repository, one unit and the paths below; nothing outside them. Gate paths: `cg/` is
`constellation-gate/src/constellation_gate/`, `T/` is `constellation-gate/tests/`.

| Grant | Repository / base | Unit and branch | Write paths (exhaustive) | Forbidden |
|---|---|---|---|---|
| **G2-GATE** — **authorized (OD-24)** | `Quantum-L9/constellation.gate` / `main` | W2, `agent/gate/w2-observed-association-ingest` | `cg/routing/hand_curated_owners.py`; `cg/routing/action_ownership.py`; `cg/resilience/replay_safety.py`; `cg/config/node_registry.yaml`; `cg/config/node_registry.l9-runtime.yaml`; `T/e2e/docker/node_registry.rail.yaml` (also the W5-S rail registry); `T/unit/test_node_registry_yaml_content_pinned.py` (the digests at :21-26 only); `T/architecture/test_seam_route_contract.py`; `T/architecture/test_enrichment_sweep_route.py` (exact sets at :119, :138 only); `T/architecture/test_observed_association_ingest_route.py` (new); `docs/contracts/observed-association-ingest-route.md` (new); `constellation-gate/.env.example` (example only); `CHANGELOG.md` | `ingress_validator.py`, `dispatch.py`, settings model, the `sync` seam, any other `T/e2e/docker/*` file, deployment config |
| **G2-EIE (W3)** — **authorized (OD-24)** | `Quantum-L9/Enrichment.Inference.Engine` / `main` (`db2cf4bb` or later) | W3, `agent/eie/w3-odoo-ingress-adapter` | new `app/services/crm/observed_association_core.py`, `app/services/crm/odoo_ingress.py`, `app/engines/observed_association_ingest.py`; `app/services/crm/observed_relationship_producer.py` (delegation only); `app/core/config.py`; `app/main.py`; `app/engines/orchestration_layer.py`; `app/engines/handlers.py`; `tools/l9_enrichment_manifest.yaml` (`contract_version` of `main`, `handlers`, `orchestration_layer` only); `docs/contracts/observed-association-ingest.md` (new); `docs/contracts/dependencies/constellation-gate.yaml`; `docs/INVARIANTS.md`; new tests `tests/unit/test_observed_association_core.py`, `tests/unit/test_odoo_ingress.py`, `tests/unit/test_observed_association_ingest_handler.py`, `tests/contracts/test_observed_association_ingest_contract.py`; the registration tests `tests/unit/test_sweep_activation.py`, `tests/unit/test_enrichment_sweep.py`, `tests/services/test_gate_registration.py`, `tests/compliance/test_architecture.py` (extend equalities only); `tests/fixtures/observed_association_ingest/` (the two golden files) | `AGENTS.md`, `TODO.md`, `tests/compliance/test_module_reachability.py`, `app/services/chassis_handlers.py`, `.pre-commit-config.yaml`, `app/services/crm/odoo_client.py`, `writeback.py`, `packet_router.py`, `observed_association_contract.py`, `gate_ingress.py`, any tenant spec |
| **G2-EIE (W5-S)** — **authorized (OD-24)** | same | W5-S, `agent/eie/w5-odoo-ingress-rail` | `tests/integration/test_observed_association_ingest_rail.py` (new); helpers under `tests/integration/` named in the PR | `tests/e2e/**`, other `tests/integration/test_*rail*` files (N16's), CEG `docker-compose*` |
| **G2-CEG** — **authorized (OD-24), tests only** | `Quantum-L9/cognitive.engine.graphs` / `main` (`e1504b9c` or later) | W4-S, `agent/ceg/w4-observed-association-odoo-fixture` | **tests only**: `tests/unit/test_observed_association_odoo_shape.py` (new); one new file under `tests/integration/` for the synthetic-tenant Facility→Facility case; a fixture under `tests/fixtures/domains/` if needed | `engine/**`, `tests/fixtures/design_packs/**`, `docker-compose*`, `engine/boot.py` |
| **G2-EIE (IV rows 23–25)** — **authorized (OD-24)** | `Quantum-L9/Enrichment.Inference.Engine` / `main` | IV-D retirement | delete `app/agents/lead_router.py`, `app/agents/deal_risk.py`, `app/agents/handoff.py`; their test classes and imports in `tests/test_agents.py` (keep `TestMCPServer`); their entries in `tests/compliance/test_module_reachability.py` `UNREACHABLE_BASELINE`; the obsolete `deal_risk.py` line in `.github/workflows/audit-pr-review.yml`; other obsolete references to the deleted modules (`AGENTS.md` append-only) | `app/agents/mcp_server.py` tools, `docs/contracts/agents/**`, `docs/contracts/node.constitution.yaml`, MCP contract tests, `packet_router.py` |
| **G2-ODOO** (deferred, OD-25) | `cryptoxdog/IB-Odoo_19` / `Staging` | W1, `agent/odoo/w1-observed-association-publisher` | Requested after G3 answers UP-9, with the UP-7 "Ask" items and the [W1 brief](lanes/W1_ODOO_PUBLISHER.md) paths | as in the W1 brief |

W4-M, W3-M and W5-P need their own later grants after G3.

## 2. Work units

| Unit | Repo (writable only after its G2) | Branch | Write paths | Depends on | Agents | Brief |
|---|---|---|---|---|---|---|
| **W1** Odoo publisher | `cryptoxdog/IB-Odoo_19` (base `Staging`) | `agent/odoo/w1-observed-association-publisher` | `plasticos_gate/services/gate_observed_association.py` (new); `plasticos_gate/services/gate_client.py` (one send function and its extra-admission action); an association outbox model keyed by facility pair (new), its security CSV, data XML and cron XML (`active=False`); a post-commit enqueue hook on the load's transition to `closed` (module named at G2-ODOO); tests; `docs/adr/ADR-023-*.md` and the index row; README and manifest version bumps | G3, G2-ODOO | builder + auditor | [lanes/W1_ODOO_PUBLISHER.md](lanes/W1_ODOO_PUBLISHER.md) |
| **W2** Gate action | `Quantum-L9/constellation.gate` (`main`) | `agent/gate/w2-observed-association-ingest` | §1a G2-GATE row | G0, G2-GATE | builder + auditor | [lanes/W2_GATE_ACTION.md](lanes/W2_GATE_ACTION.md) |
| **W3** EIE Odoo ingress adapter | `Quantum-L9/Enrichment.Inference.Engine` (`main`) | `agent/eie/w3-odoo-ingress-adapter` | §1a G2-EIE (W3) row | G0, G1(c), G2-EIE | builder + auditor | [lanes/W3_EIE_ODOO_ADAPTER.md](lanes/W3_EIE_ODOO_ADAPTER.md) |
| **W3-M** EIE mirror mapping | EIE | stacked on W3 (`PR_STACK=auto`) | `domains/plasticos/spec.yaml` (the exact G3 text), the mirror contract test data | G3, W4-M head | same builder | W3 §Mapping |
| **W4-S** CEG synthetic proof | `Quantum-L9/cognitive.engine.graphs` (`main`) | `agent/ceg/w4-observed-association-odoo-fixture` | `tests/unit/test_observed_association_odoo_shape.py` (new, synthetic tenant); `tests/integration/` case for Facility→Facility with the Odoo key shape. **Tests only.** | G0, G2-CEG | builder + auditor | [lanes/W4_CEG_MAPPING_PROOF.md](lanes/W4_CEG_MAPPING_PROOF.md) |
| **W4-M** CEG plasticos mapping | CEG | stacked on W4-S | `tests/fixtures/design_packs/plasticos/spec.yaml` (the exact G3 text, version bump per `docs/contracts/DOMAIN_SPEC_VERSIONING.md`), plus tests | G3 | same builder | W4 §Mapping |
| **W5-S** rail proof, synthetic | EIE | `agent/eie/w5-odoo-ingress-rail` | §1a G2-EIE (W5-S) row | W2, W3, W4-S **heads** (no merge needed), G2-EIE (W5-S) | builder + independent auditor | [lanes/W5_RAIL_PROOF.md](lanes/W5_RAIL_PROOF.md) |
| **W5-P** rail proof, plasticos mapping | EIE | stacked on W5-S | the same test file, plasticos case | W3-M, W4-M heads | same | W5 §Plasticos |
| **IV** residual lanes | EIE (read-only first) | per [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md) | per lane | IV-G0, and its own per-lane shared-path checks | per lane | IV_RESIDUALS |

## 3. Dependency graph

```text
G0 ──► G1 ──► G2-GATE ─► W2 ──────────┐
         │    G2-EIE  ─► W3 ──────────┼─► W5-S ──┐
         │    G2-CEG  ─► W4-S ────────┘          │
         │                                       ├─► G4
         └──► CEG CTO (P-11, P-12) ─► G3 ─► W4-M ─► W3-M ─► W5-P ──┤
                                      └──► G2-ODOO ─► W1 ─────────┘
OD-16 withdrawal lifecycle (with the CEG CTO) ─► production only
IV-G0 (D14 / D3 / C-K2 answers) ─► IV-R1 … IV-R4 ─► IV lanes A–E   (independent of III, apart from the file checks in IV_RESIDUALS)
```

- W2, W3 and W4-S run **in parallel**. They share only the frozen contract bytes. W1 waits for G3.
- W5 runs against the **open PR heads** of W2, W3 and W4-S, checked out as siblings through `L9_SEAM_GATE_ROOT` and
  `L9_SEAM_CEG_ROOT`. It does not wait for merges.
- #531, #532, #534 and #537 are merged; W3 builds on them. If G1(c) shows a textual conflict with a then-open PR, W3
  stacks on that PR's exact head (`PR_STACK=auto`) instead of waiting (OD-14 §5).
- GATE-OWN-01: W3's flag stays off in every environment until W2's registration is live there (AUDIT F-14).
- Merge order once green, all under the operator's merge authority: W4-S, then W2, then W3, then W5-S. Then W4-M, W3-M
  and W5-P once G3 is answered. W1 follows G2-ODOO; nothing activates it.

## 4. CTO runbook (EIE workspace = this repository's worktree)

```bash
GOV="$HOME/.cursor-governance"; PY="$GOV/.venv/bin/python"
"$PY" "$GOV/ops/autonomy/cto_campaign.py" --workspace "$PWD" decide ask --id D15 --question "<G0 item>" --option "<A>" --option "<B>" --recommended "<A>"
"$PY" "$GOV/ops/autonomy/cto_campaign.py" --workspace "$PWD" decide answer --id D15 --answer "<A>" --note "<operator's exact words>"
"$PY" "$GOV/ops/autonomy/cto_campaign.py" --workspace "$PWD" decide push
```

- Syntax checked against `cto_campaign.py` at Cursor-Governance `e8c1bdc`. Re-run `--help` if the clone has moved. `--free` records an answer outside the listed options.
- Never write `--note` text that the operator did not say (OD-14 §4).
- Launch each child with `cto_mode.py launch-spec` and the brief file verbatim.
- Children first enable `/coding-agent` mode (projection `l9.projection/coding-agent-execution@1`). They make no change
  until it reports ACTIVE; if it reports BLOCKED, they write `CTO-BLOCKER`.
- Children report by writing lines that start `CTO-STATUS:`, `CTO-QUESTION:` or `CTO-BLOCKER:` in their own
  transcript. They never use a cross-session send tool and never address the operator.
- Auditors are separate agents. They receive the brief and the PR head, never the builder's conclusions.
- Integration: `cto_integrate.py build` then `run`. Merge only with `stack_safe_merge.py --repo <o/n> --pr <n> --head-sha <live> --run`,
  and only under the operator's authority.

**Publication (every unit, every repository):**
1. Commit with pathspecs only.
2. `"$PY" "$GOV/ops/autonomy/l4_local.py" begin --contract-id <unit id>`, if not already begun.
3. `"$PY" "$GOV/ops/autonomy/l4_local.py" authorize-release`, as a **separate call**.
4. Write `.l9/pr/pr-intent.json` for the current HEAD.
5. `PR_REMEDIATE=0 make -C "$GOV" pr WS="$PWD"`.

There is no raw `git push`, no `gh pr create` and no MCP PR tool. Any repair after release needs a fresh
`authorize-release`.

## 5. Stop conditions (write `CTO-BLOCKER`, do not improvise)

- A line anchor no longer says what PHASE0_REBIND §5 records, and the change affects the unit's design.
- An existing test would have to be weakened, skipped or deleted (`95-test-fix-policy`).
- The design needs a new edge, label, node type, ontology term, association-key grammar change, or any extension of
  `RelationshipAssertion` or the CEG row contract (OD-14 §1).
- The unit would need to write outside its paths, or to a repository without G2.
- A name, field or symbol the brief cites does not exist at the live head. Do not invent a replacement (rule 45).
- Odoo has no closed load for the fixture pair in the test database. Build it through the ORM and the load state
  machine in the test; never write raw SQL rows, force a state, or derive pairs from anything but closed loads.
