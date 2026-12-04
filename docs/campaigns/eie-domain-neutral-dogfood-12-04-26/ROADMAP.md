# Revised domain-neutral roadmap and dependency order

## Readiness tracks (kept separate)

| Track | Meaning | Proved by |
|---|---|---|
| **Generic engine** | The native mechanisms run any published cartridge without domain code | E1–E4 plus the existing cross-cartridge contract tests |
| **RevOps** | Commercial domain (plasticos, Odoo) | Existing lanes (#543, #548, #549, G3) and the production blockers P-1…P-10. **Not this campaign.** |
| **L9** | L9 organization domain | E5 (independent), then E6 (joint) |

The bar rises one step at a time. A successful provider call is not enrichment. Enrichment is not graph admission. Graph admission is not strategic value.

## Sequence

| Lane | Objective | Depends on | Authority after admission | Exit |
|---|---|---|---|---|
| **E1** L9 reference config | Fixture cartridge `l9-org-eie`. Node `RepositoryDependency` keyed (consumer, provider, revisions). Fields `declared_ref`, `implemented_ref`, `ci_witness_revision`, `runtime_witness`, plus the inferred `dependency_status`. Rules derive status only from qualified premises and abstain otherwise. Vocabulary borrowed read-only from CEG #670. | — | Fixture plus tests only | Cartridge loads through `DomainYamlReader`; cross-cartridge contract tests pass; no `app/` diff |
| **E2** Deterministic specialist evidence | Offline extractor reads pinned clones and the S2c extract and emits v2.1 observations (`source_kind` authority class, `source_ref` coordinates). Output frozen with SHA256SUMS. | E1 (field names) | Campaign lane dir plus a unit test | Two runs give byte-identical output; every observation resolves to its cited lines |
| **E3** Minimum convergence integration | Run E2's observations through the existing `converge` handler in-process with providers disabled. Measure what comes out. **Only if OD-4 admits it:** one bounded, default-off change so a qualified observation can serve as a rule premise, with premise lineage recorded. | E1, E2 | Tests only, unless OD-4 | Either (a) the existing path yields correct `observed` and `conflicting` evidence and `unknown` derivations (no change needed), or (b) a justified, flagged change with tests |
| **E4** Provenance, inference, integrity acceptance | Assert source → observation → evidence → derivation lineage, no inflation, no provider calls, abstention, conflict preserved, commercial counter-case unchanged | E3 | Tests only | ACCEPTANCE rows A1–A10 green |
| **E5** Independent dogfood witness | Run Q-E1 and the held-out Q-E2. Write the receipt. A separate verifier replays. | E4; OD-5 non-overlap confirmation | Receipt docs plus the verifier's replay | ACCEPTANCE V1–V5; the finding is routed to the CEG CTO as a Track D seam request |
| **E6** Coordinated EIE–CEG loop | Joint witness on a local rail | E5; CEG CTO confirms boundary and revisions; the two echo gaps in OWNERSHIP closed or the loop abstains; #548 / CEG #666 settled | **Not authorized by this PR** | Separate admission |
| **E7** Additional internal sources | Topology `query-claims` / `impact` and Meta corpus query, used offline, admitted one at a time on measured E5 benefit | E5 | **Not authorized by this PR** | Separate admission |

## Critical path to first useful dogfooding

E1 → E2 → E3 → E4 → E5. E1 and the E2 extractor skeleton can run in parallel; E2 freezes field names only after E1 is fixed.

E1–E5 do **not** depend on:

- continuous CEG sync;
- a Topology ADR revision;
- corpus consolidation;
- RevOps completion;
- #535, #548, #549 or #543.

## Running in parallel on existing lanes (not this campaign)

These stay owned by the Realization lanes:

- keyless-Perplexity repair;
- N15 (polymer KB / health generalization);
- IV row 12 test;
- read-only traces for rows 4, 8 and 13;
- CEG re-pin after #662;
- `STAGED_ARTIFACTS` drift: `observation_evidence` is wired but still listed as staged (`tests/compliance/test_module_reachability.py:52`).

## Explicitly out of scope

- Hierarchical synthesis and n-ary inference.
- A universal provider framework.
- Online calls to Meta or Topology.
- Any Gate action change.
- Production flags.
- Paid calls.
- Edits to the CEG frozen snapshot or fixtures.
