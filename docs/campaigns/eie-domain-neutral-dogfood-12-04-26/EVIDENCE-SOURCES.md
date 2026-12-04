# Evidence providers and specialist sources: discovery and reuse (D3)

Rule in force: Gate is the only routing authority, TransportPacket is the only wire format, and there are no node-to-node calls (`app/core/config.py:126-131`; CEG `docs/contracts/FEEDBACK_LOOPS.md:32-34`).

## Callable interfaces

| # | Source | Interface | Class | Lawful from EIE today? |
|---|---|---|---|---|
| 1a | l9-meta-injector corpus query | `node scripts/corpus-query-cli.js --out <dir> …` → `l9.corpus-evidence-query/v1` (`l9-meta-injector/docs/corpus-evidence-query.md:13-34,116-125`) | Local read-only artifact over a hash-pinned generation | **Offline only.** Run by a lane or operator. No Gate owner, and not a node call. |
| 1b | l9-meta-injector repository model | Export `l9-meta-injector/repository-model` (`docs/public-api.md:32-44`); `scripts/repository-model-cli.js` | Deterministic query; no network | Offline only. Its capabilities list is empty and its relationships are `CONTAINS` only. |
| 2 | Topology | `l9-topology query-claims`, `impact`, `inspect-packet` (`l9-constellation-topology/src/l9_constellation_topology/cli.py:689-750`) over an existing bundle | Deterministic query | Offline only. The hosted worker is CI-dispatched (`docs/worker-contract.md:5-18`). **Calling it from EIE would bypass Gate: forbidden.** |
| 3 | CEG | Gate actions `match`, `sync`, `outcomes`, `resolve`; `health-assess` (EIE worker key excepted) (`Constellation.Gate/.../routing/hand_curated_owners.py:22-42`, `action_ownership.py:35-65`) | Hosted capability via Gate | Yes, only via `PacketRouter` (`app/engines/packet_router.py:2188`). `score` is refused to EIE's key. |
| 4 | Memory | none | — | **No.** EIE has no memory client, and Gate has no memory owner. |
| 5 | CI evidence | CEG S2c committed receipt and extract (`Cognitive.Engine.Graphs/docs/campaigns/ceg-domain-neutral-dogfood-12-04-26/lanes/S2/`); EIE `docs/campaigns/eie-ceg-gate/receipts/` | Local read-only artifact | Offline only, as repository-level reading, not a runtime contract. |
| 6 | External providers | `app/services/providers/catalog.py:37-45` (perplexity, openai, anthropic, deepseek_*, clearbit, zoominfo, apollo, hunter) | Paid | **Not authorized** in this campaign |

## Reuse assessment

The specialist-evidence carrier already exists: **request v2.1 `observations`** (`app/engines/converge_request_v2.py:48`; `{field, value, source_kind, source_ref, unit?, observed_at?, confidence?}`).

Its evidence semantics are what the brief requires (`app/engines/convergence/observation_evidence.py:14-21`):

- typed evidence in state `observed`;
- never admitted;
- never scored (confidence is only the consumer's own statement);
- never generalized beyond its own field;
- disagreement kept as `conflicting`, never reconciled;
- `independent: null`, so it can never act as a probabilistic consensus vote.

Consequences:

- **No provider framework is needed for E2.** Specialist evidence is gathered offline by a deterministic extractor run by a lane. The extractor carries authority, coordinates, freshness and lineage inside `source_kind` and `source_ref`, and submits them as observations through the existing `converge` action.
- **No new acquisition route is needed.** Gate already routes `converge` to EIE (`Constellation.Gate/.../config/node_registry.yaml:21-43`). Offline proofs (E2–E5) call the handler in-process in tests and use no network.
- **What does not exist yet**, and E3 decides:
  - (a) whether a qualified observation may be a **rule premise** (today the rule engine reads only known body fields);
  - (b) whether a derived value records **premise lineage** back to observation `source_ref`s.

  Both are generic engine semantics. Either one needs a separate justification ([DECISIONS.md](DECISIONS.md) OD-4).

### `source_ref` coordinate convention (proposed; E2 freezes it)

An observation states only what a source says (C1): a field and a value as it appears at the cited bytes. Classification, staleness and dependency status are never precomputed by the extractor; they belong to EIE's qualification and inference.

`<repo>@<40-hex sha>:<path>#L<start>-L<end>;sha256=<hex of the cited lines>`

`source_kind` takes one of the authority classes below.

| `source_kind` | Meaning |
|---|---|
| `l9.declared.contract` | Versioned contract or registry declaration |
| `l9.implemented.code` | Import, call site, or configuration in source at a pinned revision |
| `l9.configured.ci` | CI workflow pin or peer checkout. Configuration only, never execution (C3). |
| `l9.executed.ci` | Completed, successful check run on the frozen head SHA, cited by run id, conclusion and the sha256 of the frozen run record |
| `l9.demonstrated.runtime` | Deployed-runtime witness. **None is available offline.** Its absence is reported as `unknown` and never inferred. |
| `l9.observed.topology` | Topology or Meta compiled record (S2c extract), cited by `record_id` and `record_sha256` |

## Gaps that remain routed, not built

- Meta-Injector and Topology have no Gate owner. EIE will not embed them or call them. If online access is ever wanted, the request goes to the Gate and Topology owners through the operator (E7).
- There is no per-source research budget for specialist acquisition. None is needed while the extractor runs offline at zero cost (OD-3).
