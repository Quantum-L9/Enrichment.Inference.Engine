# Execution plan: gates, work units, dependency graph, CTO runbook

The pack is the spec. A CTO session runs it: it records the gates, launches the lane children with the briefs in
[lanes/](lanes/), audits, and integrates. No child decides anything a gate owns.

## 1. Gates (in order; each records its outcome before the next opens)

| Gate | Who answers | What it records | Opens |
|---|---|---|---|
| **G0: decisions** | Operator, through `cto_campaign.py --workspace <EIE> decide ask` then `decide answer`, one question per item | (a) Ledger entries for OD-1 … OD-14 with their verbatim quotes. The caller chooses ledger ids (`decide ask --id`): start at the first id unused on `main` **and** on every open PR branch, which is `D15` at planning time. Never use `D14`. (b) An answer for each of UP-1, UP-3, UP-4, UP-5, UP-6 and UP-8. (c) Confirm or drop CU entries OD-P2 and OD-P3. (d) Freeze [CONTRACTS.md](CONTRACTS.md) at its pack checksum. | G1 |
| **G1: rebind** | CTO, read-only | (a) Re-fetch every SHA in [PHASE0_REBIND.md](PHASE0_REBIND.md) §1 and re-verify every §5 anchor in any file that moved. (b) Rebind #531, #532 and #534 heads, bases and mergeability. (c) `git merge-tree --write-tree` of the planned EIE write set against each open PR's live head, for the two shared files (AUDIT §4). (d) Odoo history deep enough to pin `Staging`. (e) Record the results in PHASE0_REBIND.md in the G1 PR. | G2 |
| **G2: write authorization** | Operator, one `decide` question **per repository per unit** | Write authorization naming the repository, the unit and its write paths: **G2-EIE** (W3), **G2-GATE** (W2), **G2-ODOO** (W1, including the "Ask" items in UP-7: new model, `ir.cron` created inactive, ADR-023, version bumps), **G2-CEG** (W4). An unanswered repository stays read-only. | The authorized units |
| **G3: mapping admission** | Operator, as domain owner | UP-2 (a)(b)(c) for the plasticos tenant spec: Facility `refnamespace: res.partner`, the `EXCLUDED_FROM` sync endpoint and the single `observedfrom` key. Also UP-5's expiry meaning. Record that publishing an exclusion edge makes CEG's `exclusion_check` act on it. | W4-M, W3-M, W5-P |
| **G4: close** | CTO, then operator | Every acceptance row in [ACCEPTANCE.md](ACCEPTANCE.md) is PASS or BLOCKED with a named blocker and owner. PRs are green. The operator merges, under D10's standing rule or by explicit instruction. | — |

A refused or unanswered G3 does **not** stop W1, W2, W3 or W4-S. They are built and proven on the synthetic test
tenant pattern. Only the plasticos-mapped proof (W4-M, W3-M, W5-P) and production stay blocked (BLOCKERS D-1).

## 2. Work units

| Unit | Repo (writable only after its G2) | Branch | Write paths | Depends on | Agents | Brief |
|---|---|---|---|---|---|---|
| **W1** Odoo publisher | `cryptoxdog/IB-Odoo_19` (base `Staging`) | `agent/odoo/w1-observed-association-publisher` | `plasticos_gate/services/gate_observed_association.py` (new); `plasticos_gate/services/gate_client.py` (one send function and its extra-admission action); `plasticos_matching/models/observed_association_outbox.py` (new), its security CSV, data XML and cron XML (`active=False`); `plasticos_matching/models/match_exclusion.py` (enqueue hook only); tests; `docs/adr/ADR-023-*.md` and the index row; README and manifest version bumps | G0, G2-ODOO | builder + auditor | [lanes/W1_ODOO_PUBLISHER.md](lanes/W1_ODOO_PUBLISHER.md) |
| **W2** Gate action | `Quantum-L9/constellation.gate` (`main`) | `agent/gate/w2-observed-association-ingest` | `hand_curated_owners.py`, `action_ownership.py`, `replay_safety.py`, the three node registries, `tests/architecture/test_seam_route_contract.py`, new `tests/architecture/test_observed_association_ingest_route.py`, new `docs/contracts/observed-association-ingest-route.md`, `.env.example` (example only), `CHANGELOG.md` | G0, G2-GATE | builder + auditor | [lanes/W2_GATE_ACTION.md](lanes/W2_GATE_ACTION.md) |
| **W3** EIE Odoo ingress adapter | `Quantum-L9/Enrichment.Inference.Engine` (`main`) | `agent/eie/w3-odoo-ingress-adapter` | AUDIT §4 rows (excluding `domains/plasticos/spec.yaml`) plus the golden fixtures under `tests/fixtures/observed_association_ingest/` | G0, G1(c), G2-EIE | builder + auditor | [lanes/W3_EIE_ODOO_ADAPTER.md](lanes/W3_EIE_ODOO_ADAPTER.md) |
| **W3-M** EIE mirror mapping | EIE | stacked on W3 (`PR_STACK=auto`) | `domains/plasticos/spec.yaml` (the exact G3 text), the mirror contract test data | G3, W4-M head | same builder | W3 §Mapping |
| **W4-S** CEG synthetic proof | `Quantum-L9/cognitive.engine.graphs` (`main`) | `agent/ceg/w4-observed-association-odoo-fixture` | `tests/unit/test_observed_association_odoo_shape.py` (new, synthetic tenant); `tests/integration/` case for Facility→Facility with the Odoo key shape. **Tests only.** | G0, G2-CEG | builder + auditor | [lanes/W4_CEG_MAPPING_PROOF.md](lanes/W4_CEG_MAPPING_PROOF.md) |
| **W4-M** CEG plasticos mapping | CEG | stacked on W4-S | `tests/fixtures/design_packs/plasticos/spec.yaml` (the exact G3 text, version bump per `docs/contracts/DOMAIN_SPEC_VERSIONING.md`), plus tests | G3 | same builder | W4 §Mapping |
| **W5-S** rail proof, synthetic | EIE | `agent/eie/w5-odoo-ingress-rail` | `tests/integration/test_observed_association_ingest_rail.py` (new), harness helpers under `tests/integration/` | W2, W3, W4-S **heads** (no merge needed) | builder + independent auditor | [lanes/W5_RAIL_PROOF.md](lanes/W5_RAIL_PROOF.md) |
| **W5-P** rail proof, plasticos mapping | EIE | stacked on W5-S | the same test file, plasticos case | W3-M, W4-M heads | same | W5 §Plasticos |
| **IV** residual lanes | EIE (read-only first) | per [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md) | per lane | IV-G0, and its own per-lane shared-path checks | per lane | IV_RESIDUALS |

## 3. Dependency graph

```text
G0 ──► G1 ──► G2-ODOO ─► W1 ─────────────────────────────────────┐
         │    G2-GATE ─► W2 ──────────┐                           │
         │    G2-EIE  ─► W3 ──────────┼─► W5-S ──┐                │
         │    G2-CEG  ─► W4-S ────────┘          │                │
         │                                       ├─► G4 ◄─────────┘
         └──► G3 ─► W4-M ─► W3-M ─► W5-P ────────┘
IV-G0 (D14 / D3 / C-K2 answers) ─► IV-R1 … IV-R4 ─► IV lanes A–E   (independent of III, apart from the file checks in IV_RESIDUALS)
```

- W1, W2, W3 and W4-S run **in parallel**. They share only the frozen contract bytes.
- W5 runs against the **open PR heads** of W2, W3 and W4-S, checked out as siblings through `L9_SEAM_GATE_ROOT` and
  `L9_SEAM_CEG_ROOT`. It does not wait for merges.
- Nothing in III waits for #531, #532 or #534 to merge (OD-14 §5). If G1(c) shows a textual conflict in a shared file,
  W3 stacks on that PR's exact head (`PR_STACK=auto`) instead of waiting.
- Merge order once green, all under the operator's merge authority: W4-S, then W2, then W3, then W5-S. Then W4-M, W3-M
  and W5-P once G3 is answered. W1 is independent; nothing activates it.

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
- Odoo has no stored association instance for the fixture model in the test database. Build it through the ORM in the
  test; never write raw SQL rows or derive pairs.
