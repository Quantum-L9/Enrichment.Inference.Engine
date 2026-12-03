# N11: EIE side of P05, the synthneutral line_provenance

Lane N11, campaign `eie-capability-realization`. Builder branch: `agent/eie/n11-synthneutral-line-provenance`, from `origin/main` `8cd6413`. Cognitive.Engine.Graphs is read-only. Per M-CEG-SHA, this doc cites CEG commits at 12 characters or fewer.

## Spec (from the CTO brief)

1. The rail cartridge `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml` declares, on `Station`, `- {name: line_provenance, type: enum, values: [observed, enriched]}`. EIE then stamps `line_provenance: enriched` (`app/engines/sync_field_set.py:355-362`). The cartridge version rules hold.
2. `CEG_REVISION` moves to CEG `84bd422d45d0` (#652), and `8e90ef0d09e3` joins the single-pin test's `retired` tuple.
3. The bound fixtures are regenerated against CEG at the new pin, never by hand. Anything else keyed on the synthneutral cartridge sha is updated.
4. `make test-fast` and `make check` pass at the PR head.

## Evidence (CTO)

- CEG #652 merged at `84bd422d45d0`. Its `tests/fixtures/test_only_packs/synthneutral/spec.yaml:36` declares `line_provenance` on `Station`.
- `TEST_ONLY.json` is at r7, with a new `ceg_spec_sha256`.
- On the EIE rail, P05, P22 and P30 fail or are blocked because CEG refuses synthneutral Station rows (`N2_RAIL_SYNC_CONTRACT.md:65-163`).

## Change

1. **Cartridge.** `Station` declares `line_provenance` right after `sync_version`, with the same line and comment intent as CEG's pack.
   - The cartridge `version` stays `0.1.0`. The sweep probe pins it (`tests/e2e/gate_loop/probes/sweep_consumer_probe.py:34` `CARTRIDGE_VERSION`), and `tests/unit/test_sweep_consumer_probe.py:235` checks the cartridge against it.
   - No EIE file keys on the cartridge's sha256. The only record of it is `eie_cartridge.sha256` in CEG's read-only `TEST_ONLY.json`.
2. **Pin and fixtures.** These follow the L5-C/N8 procedure (`lanes/N8_CEG_PIN_BUMP.md`):
   - `tests/contracts/ceg_revision.py` moves from `8e90ef0d09e3` to `84bd422d45d0`.
   - In `tests/fixtures/ceg/plasticos.spec.yaml`, the target's `tests/fixtures/design_packs/plasticos/spec.yaml` bytes go under the kept header. The source sha256 `94f6f11db73f` is unchanged: the plasticos design pack, `tools/validate_domain.py` and CEG's dependency locks are byte-identical between `8e90ef0d09e3` and `84bd422d45d0`.
   - In `plasticos.spec.provenance.json`, `source_commit` names the target and `snapshot_sha256` is recomputed by script.
   - `plasticos.pair.json` is regenerated with `scripts/check_domain_compatibility.py`, using the same inputs as before: EIE PlasticOS 0.6.3 `55e337c916c0` plus its receipt, the target's design pack, and a clean CEG checkout at the target with a venv built by CEG's own `tools/deps/install_locked.sh runtime`. The tool exits 2, as before: compatibility passes and CEG approvals are Unknown. Only `ceg_source_revision`, `observed_at` and the temporary `spec_path` differ from the previous record.
   - `8e90ef0d09e3` joins `retired` in `tests/contracts/test_native_yaml_integrity.py`.

## What the target brings besides #652

CEG first-parent history from `8e90ef0d09e3` to `84bd422d45d0` includes the product changes N8 deliberately did not take:
- M16 (#639): refuse enriched batches while the two-writer contract is not live.
- D37 (#630): refuse a precedence-only startup over a served `line_provenance` domain.
- Changes in `engine/handlers.py`, `engine/settings.py`, `engine/boot.py` and `engine/feedback/graph_inference_trigger.py`.

The brief names `84bd422d45d0` as the pin, so they arrive here. Against that checkout, `tests/contracts` shows no failure attributable to them (below). The rail and deep-tier effects are the CTO's verification.

## Validation (against a CEG checkout at the target)

| Check | Result |
|---|---|
| `make check` | exit 0: ruff, ruff format, mypy and the mypy ratchet all clean |
| `make test-fast` (`CEG_REPO`, `CEG_PYTHON`, `L9_CEG_NATIVE_*` set) | exit 0: 4877 tests, 4876 passed, 1 skipped |
| `pytest tests/contracts`, also with `L9_SEAM_CEG_ROOT` set | 1806 passed, none skipped |

`test_ceg_revision_is_the_single_pin` and the cross-engine tests pass. The new pin's full sha appears only in the four files the single-pin test allows.

NOT RUN here: P05, P22 and P30 on the gate_loop rail, and the deep tier. That is the CTO's verification at the new pin before merge.

## M-F11 witnesses: the domain that does not opt out is now explicit (CTO ANSWER N11, option A)

M-F11 (`docs/campaigns/last-mile-11-30-26/DECISIONS.md:26`) is unchanged: the generic engine keeps F11 (observed values and lines sync, labelled) for a domain that does not opt out. Until N11, seven witnesses borrowed the rail cartridge as that domain, because it declared no `line_provenance`:

- `tests/unit/test_sync_field_set.py`:
  - `test_an_observed_only_childsync_collection_syncs_labelled_observed`
  - `test_enriched_wins_over_observed_and_is_labelled_enriched`
  - `test_a_malformed_observation_is_dropped_and_never_refuses_the_row`
  - `test_a_malformed_item_is_rejected_and_a_valid_observation_still_syncs`
- `tests/unit/test_plasticos_full_mode_two_writer.py::test_synthneutral_tenant_is_unchanged`
- `tests/contracts/test_converge_sync_provenance_contract.py`:
  - `test_full_mode_syncs_enriched_and_observed_each_labelled`
  - `test_legacy_mode_is_admitted_fields_with_no_observed_value`

With the marker declared, EIE correctly labels the row `enriched` and sends no observed item. That is the two-writer contract, not a defect. So the witnesses now name their domain explicitly:

- **The witness domain.** It is the rail cartridge with only `line_provenance` removed, built from the cartridge file at test time and never hand-copied, so it cannot drift. Each derivation asserts that it removed exactly that one property.
- **Each file's change.** `_contract()` in `test_sync_field_set.py`, `_synth_without_line_provenance()` in `test_plasticos_full_mode_two_writer.py`, and `_synth(..., rail=False)` in `test_converge_sync_provenance_contract.py`. The only removed lines are fixture-loading lines.
- **The assertions.** All seven witnesses' assertions are byte-identical, and pass.

New positive witnesses on the rail cartridge as served. Each shows that the cartridge is writer-scoped, stamps `line_provenance: enriched` on Station rows, and sends no observed item:
- `test_sync_field_set.py::test_the_rail_cartridge_is_writer_scoped_and_stamps_enriched`
- `test_sync_field_set.py::test_the_rail_cartridge_sends_no_observed_item`
- `test_plasticos_full_mode_two_writer.py::test_synthneutral_rail_cartridge_is_writer_scoped`
- `test_converge_sync_provenance_contract.py::test_the_rail_cartridge_stamps_enriched_and_sends_no_observed_line`, which runs through `handle_converge` and the row projection.
