# E5b report: generic field-reference operand (`value_from`), proposed

Lane E5b, campaign `eie-domain-neutral-dogfood`. This is the last OD-4 repair,
E3 gap 2. Under the CTO correction, the scope is **the generic comparator only**:
- no change to the `l9-org-eie` cartridge;
- no L9 rule, and no `dependency_status` rule;
- no new lane.

L9 rules come later, in a successor cartridge, once this comparator has been
verified independently and the vocabulary is resolved with CEG.

- **Flag.** `L9_RULE_FIELD_REFERENCES_ENABLED` (`Settings.l9_rule_field_references_enabled`),
  default off, with its own env-contract entry. Why a separate flag rather than
  `L9_OBSERVATION_PREMISES_ENABLED`:
  - The comparator is generic. It compares any two facts, with or without observations.
  - It can be verified and rolled out on its own, ahead of any L9 rule.
  - Its two operands can come from observations only when both flags are on.
- **Flag off.** A `value_from` condition never holds. That is fail-closed and
  deterministic, so its rule never fires and never earns unlock credit. A rule
  set without `value_from` behaves byte-identically. Spec validation is
  structural and does not depend on the flag.
- **Engine layer only.** No route, no auth, no Gate dispatch, no graph write.
  #548 and #549 are untouched, and so are the `l9-org-eie` fixture and the
  E1/E3/E4/E5 tests. $0, no network.

## Contract shape (proposed)

A rule condition takes **either** a literal `value` **or** a field reference
`value_from: <field>`, never both:
- The reference names another field declared on the same node, so a reference
  is never ambiguous across entities.
- Both operands are scalars with the same typed shape. Enum values must match too.
- Both carry the same declared `unit`; a unit on one side only does not match.
- Only `EQUALS`, `GT`, `LT`, `GTE` and `LTE` accept a reference. `CONTAINS`, `IN`,
  `NOTIN`, `ISTRUE`, `ISFALSE` and `EXISTS` are refused, both when the rule
  model loads and when the spec is validated.
- At evaluation, both operands must be present. If either is missing the
  condition does not hold, so nothing is derived and the target stays `unknown`.
- `EQUALS` never matches a bool against a number. The ordering operators compare
  finite numbers only, through the existing `_eval_numeric`.
- `0`, `0.0` and `false` are values, not absences.

**No inequality operator was added.** The L9 rules were withdrawn, so no first
rule needs one. The acceptance case "unequal operands under an explicitly
supported comparison" uses `GT`, `LT` and `LTE` on numeric fields, and checks
that `EQUALS` does not hold when the operands differ.

Documented in `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` (marked proposed) and
in the env contract.

## Consumer trace, as built

| Consumer | Where | Change |
|---|---|---|
| Rule model | `app/engines/inference/rule_loader.py` `RuleCondition` | Adds `value_from`, `operand_fields`, and an after-validator that requires exactly one right-hand operand, another field, and a supported operator. |
| Trigger fields, candidate selection | `RuleDefinition.trigger_fields`, `RuleRegistry.candidates_for` | Both operands. A rule is a candidate only when both are present. |
| Trigger index | `RuleRegistry.add_rule` | Indexes both operands. |
| Unlock index (planner ranking) | `build_unlock_index` | Adds the reference, de-duplicated by rule id. The left operand keeps its existing behaviour; see Finding below. |
| Evaluation | `app/engines/inference/rule_engine.py` `reference_holds`, `_try_fire`; `infer(..., field_references=)` and the cascade helpers | Compares two operands. `conditions_met` lists both. |
| Missing-field targeting | `app/engines/inference_bridge_adapter.py` `_condition_unlock_values` | Either missing operand can be the single blocker. A present pair that fails the comparison earns no credit, and neither does any reference while the flag is off. |
| Planner catalog | `InferenceBridge.get_rule_catalog` | `requires` includes both operands (via `trigger_fields`). |
| Provenance, confidence | `_provenance_record` (unchanged) | Both operands are in `inputs` and `input_confidence`. Confidence is min(rule, both operands). With E5 premises, `input_sources` names each operand's own `source_ref` values. |
| Cascade | `rule_engine._run_cascade_pass` | Unchanged. A right operand derived earlier in the same run is a working-set field. |
| Retraction | `convergence_controller._inference_pass` (unchanged) | A changed operand re-runs the rules, and a derivation whose comparison no longer holds is retracted. |
| Spec validation | `app/engines/domain_spec_schema.py` `_field_reference` | Checks same-node declaration, a different field, scalar type, same typed shape and same unit. |
| CRM field scan | `app/services/crm_field_scanner.py` `_collect_inference_fields` | Counts `value_from` as an inference input. |
| Flag wiring | `app/core/config.py`; `convergence_controller` → `InferenceBridge(field_references=…)` | Off by default. |
| `inference_bridge_v2.py` | derivation-graph path | Not changed. It reads `derived_from` edges, not rule conditions. Confirmed by the trace. |

## Acceptance evidence

Tests: [`tests/unit/test_rule_field_reference.py`](../../../../../tests/unit/test_rule_field_reference.py)
(45) and [`tests/unit/test_e5b_field_reference_converge.py`](../../../../../tests/unit/test_e5b_field_reference_converge.py)
(8). The second file runs the real handler on a `tmp_path` variant of the
test-only `freight-carriers` cartridge, the non-L9 application required by the
brief, with the rule `power_units GTE value_from contracted_units`.

| Acceptance case | Test |
|---|---|
| equal qualified operands | `test_equal_operands_fire`; `test_qualified_operands_fire_with_both_in_lineage` |
| unequal under a supported comparison | `test_unequal_operands_under_a_supported_comparison`; `test_a_failing_comparison_derives_nothing` |
| missing left operand / missing right operand | `test_a_missing_operand_never_fires`; `test_a_missing_left_operand_stays_unknown`; `test_a_missing_right_operand_stays_unknown` |
| conflicting observations | `test_conflicting_observations_are_no_operand` |
| inadmissible evidence | `test_inadmissible_evidence_is_no_operand` |
| incompatible types or units | `test_spec_refuses_an_unsound_reference`, `test_spec_refuses_an_enum_reference_with_other_values`, `test_ordering_compares_numbers_only` |
| valid `0` and `false` | `test_zero_and_false_are_values` |
| changed premise invalidates an earlier derivation | `test_a_changed_operand_retracts_an_earlier_derivation` |
| both operands in provenance and confidence | `test_both_operands_are_in_provenance_and_the_confidence_bound`; `test_qualified_operands_fire_with_both_in_lineage` |
| both operands in missing-field targeting | `test_either_missing_operand_is_targeted`; `test_both_operands_are_triggers_and_unlock_the_rule`; `test_the_planner_catalog_requires_both_operands` |
| literal-rule regression | `test_a_literal_rule_set_is_identical_with_the_flag_on`; `test_literal_rules_are_identical_with_the_reference_flag` (checked-in fixture, through the handler, flag on vs off) |
| unsupported comparison refused | `test_an_ambiguous_or_unsupported_reference_is_refused`; spec `operator` case |
| non-L9 application | the whole of `test_e5b_field_reference_converge.py` |
| flag off | `test_the_flag_off_never_fires_a_reference`; `test_the_reference_flag_off_never_fires`; `test_unlock_targets_nothing_with_the_flag_off_or_a_failing_comparison` |

**Regression.** With the flag off, everything passes unchanged: `tests/unit`,
`tests/contracts`, `tests/compliance`, `tests/test_convergence_controller.py` and
`tests/test_field_evidence_response_v2.py` give **5341 passed, 3 skipped**. The
skips are not from this change. The full suite is run in CI.

## Finding (not changed here)

`build_unlock_index` (`rule_loader.py`) de-duplicates with
`if condition.field not in index[condition.field]`. That compares a field name
with a list of rule ids, so it never de-duplicates. A rule with two literal
conditions on one field (a range, for example) is therefore listed twice for
that field, which doubles its weight in planner ranking.

Fixing it would change literal-rule planner ranking, and this lane must keep
literal behaviour byte-identical, so it is left as is and reported. The
reference operand added here is de-duplicated by rule id. The repair is one
line, `rule.rule_id not in index[...]`, plus a ranking test. It is a separate
change, for the CTO to route.

## Notes for later lanes (no code here)

- A branch name, a tag and a SHA are not comparable revision identities until
  each is resolved to a commit. `EQUALS` between two such strings compares text,
  not identity, so any L9 rule must compare resolved values.
- `EQUALS` normalises text the way the literal `EQUALS` already does: trimmed
  and case-insensitive.
