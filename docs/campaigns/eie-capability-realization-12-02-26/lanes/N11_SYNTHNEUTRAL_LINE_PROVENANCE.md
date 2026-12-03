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

- `pytest tests/contracts` with `CEG_REPO`, `CEG_PYTHON`, `L9_CEG_NATIVE_*` and `L9_SEAM_CEG_ROOT` set: 1803 passed, 2 failed. Both failures are in the open item below. `test_ceg_revision_is_the_single_pin` and the cross-engine tests pass.
- The new pin's full sha appears only in the four files the single-pin test allows.

## Open: the M-F11 witnesses use this cartridge (CTO-QUESTION)

M-F11 (`docs/campaigns/last-mile-11-30-26/DECISIONS.md:26`) says the generic engine keeps F11 (observed values and lines sync, labelled) for domains that do not opt out. Seven tests witness that rule using this rail cartridge as the domain that declares no `line_provenance`:

- `tests/unit/test_sync_field_set.py`:
  - `test_an_observed_only_childsync_collection_syncs_labelled_observed`
  - `test_enriched_wins_over_observed_and_is_labelled_enriched`
  - `test_a_malformed_observation_is_dropped_and_never_refuses_the_row`
  - `test_a_malformed_item_is_rejected_and_a_valid_observation_still_syncs`
- `tests/unit/test_plasticos_full_mode_two_writer.py::test_synthneutral_tenant_is_unchanged`, whose docstring reads "A cartridge that declares no `line_provenance` gets no writer label and keeps its observed lines".
- `tests/contracts/test_converge_sync_provenance_contract.py`:
  - `test_full_mode_syncs_enriched_and_observed_each_labelled`
  - `test_legacy_mode_is_admitted_fields_with_no_observed_value`

Once the cartridge declares the marker, EIE correctly stops sending observed items and labels the row `enriched`, so those assertions no longer describe this cartridge. This is not a product defect: the product behaves as the two-writer contract says. The witnesses need a cartridge that does not opt out. They are not edited, skipped or weakened here, pending the CTO's answer.

Recommended: keep every assertion as it is and point those seven witnesses at a non-writer-scoped Station spec, namely this cartridge minus its `line_provenance` property, built in the tests. Then add witnesses that the rail cartridge, now writer-scoped, stamps `enriched` and sends no observed item. This touches three test files outside N11's write paths.

NOT RUN yet: `make test-fast` and `make check` at the head. Both wait on the answer above.
