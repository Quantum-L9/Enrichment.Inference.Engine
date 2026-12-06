# `l9-org-eie` → CEG `l9-org` term mapping (C6)

One L9 domain meaning across CEG and EIE. The cartridge id `l9-org-eie` is
distinct (OD-2). Its meaning is not. Every node, field and relation of
[`spec.yaml`](spec.yaml) either maps to a CEG `l9-org` term or is listed as a
**proposed shared extension** for the CEG CTO. A proposed extension is not an
EIE-only meaning. It stays unadmitted until CEG decides.

- **CEG source:** `Quantum-L9/Cognitive.Engine.Graphs` @ `fe9d86de2e56c2f1c010a7a0795eb7e242a127a9`,
  `tests/fixtures/design_packs/l9-org/spec.yaml`, sha256
  `cf83c837fe2171b37f8f1b6712f60f9736f422e4f1e0e7e2d77b37eb48e4e482` (verified at
  authoring). The pack is `0.1.0-proposed` (CEG #670), read-only, never modified.
- **Status column:** `mapped` means one CEG term carries exactly this meaning.
  `proposed shared extension` means no CEG term does; the nearest CEG terms are
  named so the extension can be placed in CEG's vocabulary rather than beside it.

## Node

| `l9-org-eie` term | Status | CEG `l9-org` term | Note |
|---|---|---|---|
| `RepositoryDependency` | proposed shared extension | nearest: `Repository` (both endpoints); `DEPENDS_ON` | CEG's `DEPENDS_ON` is `Capability → Capability` and carries no revision. A dependency between two repositories at two exact revisions has no CEG term. Proposal: admit repository-grain `DEPENDS_ON` (`Repository → Repository`) keyed by both endpoints' `revision`, or a reified node with that key. |

## Fields

| `l9-org-eie` field | Status | CEG `l9-org` term | Note |
|---|---|---|---|
| `consumer_repository_id` | mapped | `Repository.repository_id` | The dependent (downstream) endpoint. |
| `provider_repository_id` | mapped | `Repository.repository_id` | The depended-on (upstream) endpoint. |
| `consumer_revision` | mapped | `Repository.revision` | The consumer endpoint's revision. |
| `provider_revision` | mapped | `Repository.revision` | The provider endpoint's revision. |
| `declared_ref` | proposed shared extension | nearest: `Repository -DECLARES-> Contract`, `Contract.contract_version` | The provider ref that the consumer's contract or registry *declares* (`source_kind` `l9.declared.contract`). That is a reference to the provider, not the declaring contract's own version, so `contract_version` does not carry it. |
| `implemented_ref` | proposed shared extension | none | The provider ref that the consumer's code or configuration pins (`l9.implemented.code`). |
| `ci_witness_revision` | proposed shared extension | none. Not `Capability.readiness_state` | The provider revision that a completed, successful CI run on the consumer revision executed against (`l9.executed.ci`). CI configuration (`l9.configured.ci`) is never its evidence (C3). It is not `readiness_state: ready_by_configuration`. |
| `runtime_witness` | proposed shared extension | none | A deployed-runtime witness (`l9.demonstrated.runtime`). None is available offline. Absence is `unknown`. |
| `dependency_status` | proposed shared extension | none. Not `Finding.finding_state` or `Capability.readiness_state` | Inferred only. Values `consistent`, `stale`, `conflicting`, `unknown`, and deliberately no `absent` (A7). `stale` means a temporally stale declaration. `conflicting` means a simultaneous contradiction (C3, A6, A6b). |

## Relations and identity

| `l9-org-eie` construct | Status | CEG `l9-org` term | Note |
|---|---|---|---|
| consumer → provider (the dependency itself, carried by the two `*_repository_id` key fields) | proposed shared extension | nearest: `DEPENDS_ON` | Points the same way as CEG's: downstream `DEPENDS_ON` upstream. Only the endpoint type (`Repository`) and the revision key are new. |
| composite key `(consumer_repository_id, provider_repository_id, consumer_revision, provider_revision)` (`semantic_registry.canonical_entities`) | proposed shared extension | nearest: CEG's single `idproperty` per node (`repository_id`, …) | CEG identifies each node by one id property. This node's identity is the four-part key, with no surrogate id. |

## Source authority (request v2.1 carrier, not cartridge fields)

These are not in `spec.yaml`. They are the observation fields that carry where each value comes from (`app/engines/converge_request_v2.py:48`). They are listed so they cannot become a second provenance vocabulary beside CEG's.

| EIE carrier field | Status | CEG `l9-org` term | Note |
|---|---|---|---|
| observation `source_ref` (`<repo>@<sha>:<path>#L<a>-L<b>;sha256=<hex>`) | proposed shared extension | nearest: `record_ref` | Both point at the record that states the value. `source_ref` adds a pinned revision, a line span and a content hash. |
| observation `source_kind` (`l9.declared.contract`, `l9.implemented.code`, `l9.configured.ci`, `l9.executed.ci`, `l9.demonstrated.runtime`, `l9.observed.topology`) | proposed shared extension | nearest: `source_class` (`compiled`, `curated`) | An authority-class refinement. It is not a renaming of `compiled`/`curated`, and no `source_kind` is asserted equal to either value. |

## Open for E3

I don't work around these gaps. They are E3's measurement. OD-4 (a generic
engine change) is deferred and nothing here is repaired. Each gap is stated at
the frozen EIE revision this lane branched from.

1. **An observation cannot be a rule premise.** A rule condition reads one field
   of the working entity (`app/engines/inference/rule_engine.py:173-176`,
   `entity.get(cond.field)`). It cannot name an observation's `source_kind` or
   `source_ref`. So no rule can require that a value came from a qualified
   source, for example "`ci_witness_revision` stated by `l9.executed.ci`".
2. **No field-to-field comparison.** `RuleCondition.value` is a literal
   (`app/engines/inference/rule_loader.py:86-91`). `RuleOutput.value_expr` is
   emitted verbatim (`rule_loader.py:98`, `rule_engine.py:184`). Agreement or
   staleness between `declared_ref`, `implemented_ref`, `ci_witness_revision`
   and `provider_revision` can't be stated without a repository-specific literal
   revision, which C2 forbids.
3. **No absence test.** `EXISTS` holds only for a present value
   (`rule_engine.py:146`), and every other operator on a missing field does not
   fire (`rule_engine.py:177`). A rule therefore cannot derive
   `dependency_status: unknown`. Abstention can only show up as no derivation at
   all. E3/E4 measure whether the existing path then reports `unknown` rather
   than leaving the field missing (A7).
4. **Lineage stops at the rule.** A fired rule records `rule_id`,
   `conditions_met` (field names only), `confidence` and `priority`
   (`rule_engine.py:19-25`). The rule set's `rule_or_model_version` is on the
   definition (`rule_loader.py:139`). No premise `source_ref` is part of the
   record. E3 measures whether any later stage restores it (A8).
5. **Rule confidence is a literal of the rule.** E3/E4 measure whether a derived
   confidence is bounded by its weakest premise (A5).

Consequence for the cartridge: because of gaps 1–3, it declares no rule that
derives `dependency_status` (`inference_rules: []`), so it abstains on every
input. Any rule written today would either embed a real revision (C2) or treat
bare presence as qualification (C4).
