# `l9-ops` cartridge → CEG `l9-ops` pack term mapping

One domain meaning across CEG and EIE. The cartridge id equals the CEG pack id,
because `eie-ceg-sync/v2` requires the tenant identity to match. Every node and
field of [`spec.yaml`](spec.yaml) either maps to a term of the CEG pack or is
listed as **EIE evidence only**: a per-repository aggregate that EIE reads as a
premise and never sends to CEG.

- **CEG source:** `Quantum-L9/Cognitive.Engine.Graphs` branch
  `claude/gallant-goodall-ptbv66` @ `78244782693e9ef059c601e87e7942cfc3b1b777`,
  `tests/fixtures/design_packs/l9-ops/spec.yaml` (`0.3.0-proposed`), sha256
  `42f08e4efc9c6a3162e70eb960e05393501983546ceceedbdb51976621d609a1`. The bytes
  are vendored read-only at `tests/fixtures/ceg/l9-ops.spec.yaml`. The pack is a
  proposed design pack on an unmerged branch, not a reviewed or deployed one.
- **Predecessor:** `tests/fixtures/cartridges/l9-org-eie` stays frozen. This
  cartridge carries none of its terms: `RepositoryDependency` and its witness
  fields need a dependency vocabulary no published source supplies yet.

## Node and fields

| `l9-ops` cartridge term | Status | CEG `l9-ops` term | Note |
|---|---|---|---|
| `Repository` | mapped | `Repository` | Same node, same stable id. |
| `repository_id` | mapped | `Repository.repository_id` | `repo:<owner>/<name>`, the Topology Packet's own id. The key; there is no `name` field. |
| `revision` | mapped | `Repository.revision` | `git:<40 hex>`, the revision the packet was compiled from. |
| `packet_id` | mapped | `Repository.packet_id` | The accepted Topology Packet. |
| `provided_capability_count` | EIE evidence only | none; CEG holds the `PROVIDES` edges | Distinct `Capability` targets of the repository's lowered `PROVIDES` rows. |
| `provided_capability_kinds` | EIE evidence only | none; CEG holds `Capability.capability_kind` | Distinct kinds of those capabilities. |
| `repository_dependency_count` | EIE evidence only | none; CEG holds the `DEPENDS_ON` edges | Distinct repositories the lowered `DEPENDS_ON` rows point to. |
| `repository_dependent_count` | EIE evidence only | none; CEG holds the `DEPENDS_ON` edges | Distinct repositories whose lowered `DEPENDS_ON` rows point here. |
| `provides_capabilities` | EIE evidence only | none | Computed: true when `provided_capability_count` ≥ 1. Never false. |
| `has_observed_dependents` | EIE evidence only | none | Computed: true when `repository_dependent_count` ≥ 1. Never false. |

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

The cartridge declares CEG's Repository endpoint key for key, and
`check_compatibility` passes against the vendored pack
(`tests/contracts/test_l9_ops_cartridge.py`). The row is `repository_id`,
`revision` and `packet_id`.

Nothing is sent today, and that is the correct result of the existing rules:

1. CEG's pack declares no `revision_provenance` or `packet_id_provenance`. A
   field without its companion syncs in legacy mode, and legacy mode never
   sends an observed value (`docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` "Sync
   provenance"). Declaring the companions here first would make EIE send a
   property CEG does not declare, which the compatibility contract refuses.
2. CEG's own lowering already carries `revision` and `packet_id` in its
   repositories batch. If CEG later declares the companions, the cartridge
   should declare them with `syncobserved: false`, as the two-writer rule
   requires, so EIE never echoes a value the lowering writes itself.
3. The two computed fields and the four aggregates are not CEG properties.

So an EIE value reaches the `l9-ops` graph only after CEG's pack owner declares
a property for it. That is a CEG pack decision, recorded as open in the slice 2
README. No engine code is involved on either side.
