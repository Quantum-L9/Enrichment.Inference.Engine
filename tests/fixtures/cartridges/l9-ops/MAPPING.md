# `l9-ops` cartridge → CEG `l9-ops` pack term mapping

One domain meaning across CEG and EIE. The cartridge id equals the CEG pack id,
because `eie-ceg-sync/v2` requires the tenant identity to match. Every node and
field of [`spec.yaml`](spec.yaml) either maps to a term of the CEG pack or is
listed as **EIE evidence only**: a per-repository aggregate that EIE reads as a
premise and never sends to CEG.

- **CEG source:** `Quantum-L9/Cognitive.Engine.Graphs` `main` @
  `b51932e1` (PR #979),
  `tests/fixtures/design_packs/l9-ops/spec.yaml` (`0.12.0-proposed`), sha256
  `ee6a887c9be63c4edd2fb9963a327d4b6f1af2fd436b6d8ccd29ee90700d67b1`. The bytes
  are vendored read-only at `tests/fixtures/ceg/l9-ops.spec.yaml`. The pack is a
  proposed design pack, not a reviewed or deployed one. Since the `0.3.0` this
  cartridge was first written against, it gained the Strategic Plan nodes,
  edges and direction (`0.4.0`, another writer's; this cartridge maps none of
  them) and the two provenance companions below (`0.5.0`). `0.6.0` and `0.7.0`
  took the Plan's text and names out of those nodes; Repository did not change.
  `0.8.0` added the `RepositoryReference` node and the `repository_references`
  direction, and `0.10.0` added fact currentness (confirmed/unconfirmed/
  retired from stored edge evidence) and a `sync_version` stale guard on the
  synced nodes. `0.11.0` declares the two-writer row marker `line_provenance`
  on Repository, so EIE's joint-retraction path can name enriched rows for
  withdrawal; the marker is row metadata EIE stamps, never a cartridge field.
  Reconciliation against `0.11.0` (2026-12-31): this cartridge
  still maps exactly `revision` + `packet_id` (with companions) and nothing
  else; `sync_version` is row metadata EIE stamps from its durable sync
  intent when it sends, never a cartridge field. The references direction and
  fact-status reporting are CEG read surfaces over Topology-lowered facts;
  they change no EIE term and send nothing. `0.12.0` enables the pack's
  `feedbackloop` block with signal-weight learning and names its outcome
  label `ProviderOutcome` (the feed-verification loop: CEG #979, producer
  Cursor-Governance #2542). It changes no EIE term: EIE sends no outcomes,
  and the cartridge maps none of the feedback block.
- **Predecessor:** `tests/fixtures/cartridges/l9-org-eie` stays frozen. This
  cartridge carries none of its terms: `RepositoryDependency` and its witness
  fields need a dependency vocabulary no published source supplies yet.

## Node and fields

| `l9-ops` cartridge term | Status | CEG `l9-ops` term | Note |
|---|---|---|---|
| `Repository` | mapped | `Repository` | Same node, same stable id. |
| `repository_id` | mapped | `Repository.repository_id` | `repo:<owner>/<name>`, the Topology Packet's own id. The key; there is no `name` field. |
| `revision` | mapped | `Repository.revision` | `git:<40 hex>`, the revision the packet was compiled from. |
| `revision_provenance` | mapped | `Repository.revision_provenance` | Row metadata: the label of the `revision` value sent, `observed` or `enriched`. Not a value field. |
| `packet_id` | mapped | `Repository.packet_id` | The accepted Topology Packet. |
| `packet_id_provenance` | mapped | `Repository.packet_id_provenance` | Row metadata: the label of the `packet_id` value sent. Not a value field. |
| `provided_capability_count` | EIE evidence only | none; CEG holds the `PROVIDES` edges | Distinct `Capability` targets of the repository's lowered `PROVIDES` rows. |
| `provided_capability_kinds` | EIE evidence only | none; CEG holds `Capability.capability_kind` | Distinct kinds of those capabilities. |
| `repository_dependency_count` | EIE evidence only | none; CEG holds the `DEPENDS_ON` edges | Distinct repositories the lowered `DEPENDS_ON` rows point to. |
| `repository_dependent_count` | EIE evidence only | none; CEG holds the `DEPENDS_ON` edges | Distinct repositories whose lowered `DEPENDS_ON` rows point here. |
| `provides_capabilities` | EIE evidence only | none | Computed: true when `provided_capability_count` ≥ 1. Never false. |
| `has_observed_dependents` | EIE evidence only | none | Computed: true when `repository_dependent_count` ≥ 1. Never false. |
| `has_observed_dependencies` | EIE evidence only | none | Computed (0.4.0): true when `repository_dependency_count` ≥ 1. Never false. |
| `provides_command_capability` | EIE evidence only | none | Computed (0.4.0): true when `provided_capability_kinds` contains `command`. Never false. |
| `provides_http_route_capability` | EIE evidence only | none | Computed (0.4.0): true when `provided_capability_kinds` contains `http-route`. Never false. |
| `provides_library_export_capability` | EIE evidence only | none | Computed (0.4.0): true when `provided_capability_kinds` contains `library-export`. Never false. |
| `has_multi_kind_capability_surface` | EIE evidence only | none | Computed (0.4.0): true when the kinds list holds any pair of known kinds. Never false. |
| `is_dependency_integration_point` | EIE evidence only | none | Computed (0.4.0): true when both `has_observed_dependents` and `has_observed_dependencies` hold (cascade). Never false. |

CEG properties the cartridge does not declare as fields: `publication_run_id`,
`observed_at`, `source_class` and `record_ref`. They are provenance of a row.
On the EIE side they travel on each observation (`source_ref`, `observed_at`).

## Source authority

| Observation member | Value | Note |
|---|---|---|
| `source_kind` | `l9.observed.topology` | The kind the frozen `l9-org-eie` mapping already lists for Topology evidence. Every observable field declares it as its only `evidence_classes` entry. No new kind is introduced. |
| `source_ref` | packet id and bundle manifest digest | A row fact cites the row's `record_ref`; an aggregate cites the lowered batch digest and each contributing packet. |
| `observed_at` | the publishing run's `published_at` | Never the packet's `created_at`. |

## Sync

The cartridge (since 0.2.0) declares CEG's Repository endpoint key for key, and
`check_compatibility` passes against the vendored pack
(`tests/contracts/test_l9_ops_cartridge.py`). The row is `repository_id`,
`revision`, `packet_id` and the two companions.

1. **`revision` and `packet_id` sync in full mode.** CEG's pack declares
   `revision_provenance` and `packet_id_provenance` since `0.5.0`, and the
   cartridge declares the same two companions with the same shape
   (`docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` "Sync provenance"). A converge
   whose only evidence for them is a request observation selects each value
   labelled `observed`.
2. **`syncobserved` is left at its default (true).** An earlier version of this
   file said the cartridge would set `syncobserved: false` once CEG declared the
   companions. That would make the declaration pointless here: EIE never admits
   an enriched `revision` or `packet_id` (no provider is asked and no rule
   derives them), so with the observed fallback off neither value could ever be
   sent. `syncobserved: false` is for a field whose observation another writer
   owns and EIE must not echo, as in `domains/plasticos`. Here the observation
   is the only value EIE holds, and it is the same fact, from the same accepted
   packet, that CEG's lowering writes. CEG's lowering sends no companion; a row
   from EIE states its label.
3. **The four aggregates and the two computed fields are never sent.** They are
   `evidenceonly`, they are not CEG properties, and they declare no companion.

No live sync to CEG has been run. Whether one runs is an operator decision:
`CONVERGE_GRAPH_SYNC_ENABLED` is pinned false in production, and
`L9_OBSERVATION_PREMISES_ENABLED` is off by default. No engine code changed on
either side.
