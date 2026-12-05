# First dogfooding proof: one real L9 knowledge gap (D4)

## The gap

CEG's S2c receipt (`Cognitive.Engine.Graphs/docs/campaigns/ceg-domain-neutral-dogfood-12-04-26/lanes/S2/COMPILE-RECEIPT.md:95`, CEG #669) records F1:

> compiled evidence names no immediate repository dependency of CEG. There are zero repository-to-repository edges … CEG source mentions Gate and EIE, but the producer emits no assertion for them (`MISSING_PRODUCER_ASSERTION` class).

F1 records a missing producer assertion, not evidence that a dependency is absent. CEG's S2 lowering (CEG #671, LOWER-RECEIPT finding L4) confirms the S1 ontology still has no Repository-level edge for Gate or EIE.

Frozen revisions:

| Repository | Revision |
|---|---|
| CEG | `0c0a3d92` |
| Gate | `1b599afb` |
| EIE | `856901f8` |
| Topology | `1adca2d4` |
| Meta | `540e13f7` |

## Pre-registered questions (frozen at admission)

### Q-E1: known-answer regression and reproducibility witness (C2)

At EIE `856901f8`: what is EIE's dependency on Constellation.Gate, and at which Gate revision?

Answer separately for each authority class:

1. **declared**: a versioned contract or registry entry, on either side;
2. **implemented**: an import, call site or configuration in source;
3. **configured in CI**: a workflow pin or peer checkout. Configuration only; it is not evidence that anything ran (C3);
4. **executed in CI**: a completed, successful check run on the pinned EIE revision that exercises the Gate peer, cited by run id and conclusion;
5. **demonstrated at runtime**: a deployed witness.

A class with no qualifying evidence is `unknown`, never `absent`.

Phase 0 saw these sources by hand, so Q-E1 is **not** discovery. It shows that EIE reproduces a known answer with exact provenance, deterministically, and keeps temporal staleness distinct from contradiction.

### Q-E2: held out; the answer is held independently (C2)

At the frozen revisions: is there any declared, implemented, CI-configured or CI-executed dependency, in **either direction**, between EIE and l9-constellation-topology, and between EIE and l9-meta-injector?

- Accepted evidence includes the pinned Topology (`1adca2d4`) and Meta (`540e13f7`) sources themselves, plus their compiled S2c records. EIE-side evidence alone does not settle a direction.
- Abstention is a valid answer. "No qualifying evidence in the scanned classes" must never be turned into "no dependency".
- The reference answer is produced and committed **only** by the independent verifier, as a salted commitment, before E2 output exists ([lanes/VERIFY/PREREG.md](lanes/VERIFY/PREREG.md)). It is never written to Memory, a brief, a PR, or any file an execution lane reads, until reveal.

### Collision check

Q-E1 and Q-E2 avoid CEG VERIFY Q1–Q15: consumers of CEG, Gate routing of CEG actions, and the retraction wire. Execution lanes do not read the VERIFY key. The operator confirms non-overlap with the CEG CTO (OD-5).

## Accepted evidence

**Accepted:**

- source bytes at the frozen revisions: contracts, source, configuration, CI workflows and tests in EIE, Gate, Topology and Meta;
- the S2c committed extract at CEG artifact revision `81d4138b80d6cc0c95814ac1d14be668c8191599` (subject `0c0a3d92`), cited by `record_id` and `record_sha256`;
- for the `executed in CI` class only: a GitHub check-run record for the frozen head SHA, fetched once read-only, frozen into the extract with its run id, conclusion and the sha256 of the fetched JSON. Replay never refetches it.

**Not accepted:**

- prose summaries, including this pack and CEG campaign prose;
- model output;
- provider calls;
- Memory;
- anything newer than the frozen revisions.

## Staleness versus contradiction (C3)

- **Temporally stale declaration.** A statement true when it was written that a later revision of its subject supersedes. The extractor records it as an observation with its own revision. Whether it is stale is decided by comparing revisions and their timestamps, never by the extractor.
- **Simultaneous contradiction.** Two observations about the same subject at the same effective revision that disagree. These are kept as `conflicting` with both candidates and `resolution: null`.

The frozen EIE `856901f8` contains a dependency declaration that predates the Gate revision it describes. Classifying it correctly is part of the Q-E1 witness. The verifier checks the classification; the extractor does not label it.

## Baseline arm (direct investigation, Phase 0)

| Measure | Baseline |
|---|---|
| Method | One discovery agent plus two direct shell inspections across 3 clones |
| Wall-clock time | Not measured |
| Q-E1 | Answered informally: paths and lines, no content hashes. It did not separate CI configuration from execution, and called the staleness a "conflict" without classifying it. |
| Q-E2 | Not investigated |
| Replayable | No |

## Benchmark: expected incremental intelligence (measured in E5; C1)

Three contributions are measured separately: **acquisition** (the extractor), **qualification** (EIE's evidence handling), and **inference** (EIE rules). The baseline is above.

| Metric | Contribution | EIE arm must show |
|---|---|---|
| Source coverage: observations per authority class, every one resolving to exact bytes | acquisition | All five classes attempted for Q-E1 and both directions of Q-E2. Runtime: `unknown`. |
| Configured versus executed CI kept distinct | qualification | No `executed` claim without a run record |
| Stale versus contradictory classified correctly | qualification and inference | Matches the verifier |
| No confidence inflation (N sources stay one value with N sources; confidence null unless stated) | qualification | 0 violations |
| Derived dependency status per class, with rule and premise lineage | inference | Each derived value names rule id, version and premise `source_ref`s, **or** C4 reports the exact missing capability (OD-4 open). **Never faked.** |
| Q-E2 agreement with the held-out answer | end-to-end | Revealed and scored after E5 |
| Byte-identical replay by the verifier | reproducibility | Empty diff |
| Provider calls and spend | — | 0 and $0 |

The objective is **incremental intelligence beyond what the extractor acquired**. If inference adds nothing over qualified acquisition, E5 reports exactly that.

## Representation boundary (C6)

The CEG l9-org pack (main `fe9d86d`, pack sha256 `cf83c837…4482`) has no Repository→Repository or consumes-Contract edge. EIE findings return as an evidence artifact under `lanes/E5/`. Any needed term (for example a repository-dependency relation) is a *proposed shared extension* routed to the CEG CTO as a Track D seam request. No field, edge, action or wire format is invented.

## Commercial counter-case

The same harness runs the existing `plasticos` cartridge and the `tests/fixtures/cartridges/freight-carriers` fixture through the identical observation → evidence → rule path. The existing suites must not regress.
