# First dogfooding proof: one real L9 knowledge gap (D4)

## The gap

CEG's S2c receipt (`Cognitive.Engine.Graphs/docs/campaigns/ceg-domain-neutral-dogfood-12-04-26/lanes/S2/COMPILE-RECEIPT.md:95`, CEG #669) records F1:

> compiled evidence names no immediate repository dependency of CEG. There are zero repository-to-repository edges … CEG source mentions Gate and EIE, but the producer emits no assertion for them (`MISSING_PRODUCER_ASSERTION` class).

F1 records a missing producer assertion. It is **not** evidence that the dependency is absent. The five compiled revisions were:

| Repository | Revision |
|---|---|
| CEG | `0c0a3d92` |
| Gate | `1b599afb` |
| EIE | `856901f8` |
| Topology | `1adca2d4` |
| Meta | `540e13f7` |

## Pre-registered question (frozen at admission of this PR)

**Q-E1.** At EIE `856901f8`: what is EIE's dependency on Constellation.Gate, and at which Gate revision?

Answer separately for each authority class:

1. **declared**: a versioned contract or registry declaration on either side;
2. **implemented**: an import, call site or configuration in source;
3. **demonstrated in CI**: a pinned peer checkout plus tests run against it;
4. **demonstrated at runtime**: a deployed witness.

A class with no qualifying evidence is reported `unknown`, never `absent`.

**Q-E2 (held out; nobody investigated it in Phase 0).** At the same revisions: is there any declared, implemented or CI-demonstrated dependency between EIE and l9-constellation-topology, or between EIE and l9-meta-injector, in either direction?

The correct output may be **abstention**. "No qualifying evidence in the scanned classes" must not be turned into "no dependency".

### Why these questions

- **Consequential.** S2 lowering takes contract-declared dependencies as `curated` facts (`…/SUCCESSOR-CAMPAIGN.md:46`; F1 ruling). A qualified, revision-bound EIE→Gate finding is exactly the input that lowering lacks.
- **Bounded.** Three repositories, at pinned revisions, all present in the local clones.
- **No collision with VERIFY.** CEG VERIFY Q1–Q15 cover consumers of CEG, Gate routing of CEG actions, and the retraction wire (`…/lanes/VERIFY/QUESTIONS.md:48-86`; PREREG F14 is EIE's CEG pin). Q-E1 and Q-E2 avoid all of them. The E5 lane does not read VERIFY key items. The CEG VERIFY lane confirms non-overlap through the operator before E5 runs (OD-5).

## Accepted evidence

Only sources at the pinned revisions count, cited by the `source_ref` convention in [EVIDENCE-SOURCES.md](EVIDENCE-SOURCES.md):

- EIE contracts, source, configuration, CI workflows and contract tests;
- Gate registry and routing source;
- the S2c committed extract, cited by `record_id` and `record_sha256`.

Not accepted:

- prose summaries, including this file and the CEG campaign prose;
- model output;
- any provider call;
- Memory;
- anything newer than the pinned revisions.

## Direct-investigation baseline (Phase 0, disclosed)

Phase 0 answered Q-E1 by hand while scoping, using one discovery agent plus two direct shell inspections across 3 clones; wall-clock time was not measured. That is the baseline arm. The phase 0 observations were:

| Class | Phase 0 observation |
|---|---|
| declared (EIE) | `docs/contracts/dependencies/constellation-gate.yaml` v2.2.0 |
| declared (Gate) | `constellation-gate/src/constellation_gate/config/node_registry.yaml:21-43` (`enrichment-engine`, owner `eie`) |
| implemented | `app/services/gate_client.py:28` imports `constellation_node_sdk.gate`; `app/core/config.py:126-131` (Gate is the only peer) |
| demonstrated in CI | `.github/workflows/ci.yml:398,693` `GATE_SUBJECT_SHA: 1b599afb…`; `:462` checks it out; `:540` asserts the peer HEAD |
| demonstrated at runtime | none available offline: `unknown` |
| **conflict** | The EIE declaration (v2.2.0 header) says Gate routing for `observed-association-ingest`, Gate #117, is "PENDING, NOT MERGED". Gate #117 merged as `1b599afb` (2026-12-04T04:12Z), which is the revision EIE CI pins. **The declaration is stale against the implementation and the CI witness.** |

The stale declaration is left unrepaired by this PR on purpose: the E5 run must find it blind. It is repaired after E5 (OD-7).

Because Phase 0 saw these sources, Q-E1 cannot show discovery. It proves the mechanism: qualified, replayable findings with exact provenance and a structured conflict. **Q-E2 carries the discovery and abstention test.**

## Expected incremental benefit (pre-registered, measured in E5)

| Metric | Baseline (Phase 0, by hand) | EIE arm must achieve |
|---|---|---|
| Classes answered with exact `source_ref` | Informal paths and line numbers; no content hashes | 4 of 4: 3 with coordinates plus content sha256; runtime `unknown` |
| Stale-declaration conflict | Found by a human reading prose | Emitted as a `conflicting` evidence entry with both candidates, unreconciled |
| Replay | Not replayable | An independent verifier reproduces byte-identical findings from the pinned revisions |
| Q-E2 | Not investigated | A correct per-class answer with no absence claimed from missing evidence; extractor cost ≤ 1 lane-hour |
| Provider calls and spend | 0 | 0 |
| Confidence inflation | n/a | The same fact seen in N sources yields N `sources` entries under one `observed` value. `confidence` is null unless stated; no derived confidence exceeds its premises. |

## Representation boundary

The CEG l9-org pack (#670 @ `19f186c0`, `tests/fixtures/design_packs/l9-org/spec.yaml` sha256 `cf83c837…4482`) has no Repository→Repository edge and no "consumes Contract" edge.

Findings therefore return as an **EIE evidence artifact** under `lanes/E5/` of this campaign. They are routed to the CEG CTO as a Track D seam request (`…/DEPENDENCY-ORDER.md:45`). No field, edge, action or wire format is invented to force the result into the graph.

## Commercial counter-case (same mechanisms)

The same offline harness runs the existing `plasticos` cartridge and the `tests/fixtures/cartridges/freight-carriers` fixture through the identical observation → evidence → rule path. This shows the mechanisms are the same across domains. The ordinary commercial test suites must stay green (no regression).
