# N8: bump EIE's CEG pin to a CEG that stores X_confidence companions

Lane N8, campaign `eie-capability-realization`. Builder branch: `agent/eie/n8-ceg-pin-bump`, from `origin/main` `42683fa`. Cognitive.Engine.Graphs is read-only. Per M-CEG-SHA, this doc cites CEG commits at 12 characters or fewer; the full pin lives only in the four files `test_ceg_revision_is_the_single_pin` allows.

## Spec (from the CTO brief)

- `CEG_REVISION` names the target.
- The bound fixtures are regenerated and verified.
- `test_ceg_revision_is_the_single_pin` passes, and PR CI is green.
- The CTO verifies the result with the deep tier's two-writer seam.

## Why

Lane N7 (#519) classified the 3 two-writer seam failures as (b). At the old pin `296082d`, CEG drops `name_confidence`: declared projection keeps only declared keys, the plasticos pack does not declare that key, and the old pin has no companion handling. EIE already sends the companion correctly. Companion handling landed on CEG main after the pin, in four steps:
- `9552b2b`: L10 enriched extension capture, engine (stack 1/4).
- `33a6d27`, `df722b0`: #616.
- `f785547`: #614, the L10 capture integration witnesses (stack 4/4).
- `8e90ef0`: #629, M-XCONF-2, which witnesses A2 (b): confidence moves with the value, on Neo4j.

## Target: `8e90ef0` (CEG #629), not CEG main `1e2df88`

- **It is the oldest CEG main commit that contains all of it.** On CEG's first-parent history, `8e90ef0` is the #629 merge. `9552b2b`, `33a6d27`, `df722b0` and `f785547` are all its ancestors. At `8e90ef0`, `engine/config/settings.py` carries `sync_enriched_extension_capture_enabled`, with the X_confidence companion stored beside its value.
- **Nothing EIE pins changes after it.** From `8e90ef0` to `1e2df88`, the plasticos design pack, both TEST_ONLY packs and `tools/validate_domain.py` are byte-identical. The only engine changes are in `engine/handlers.py` (+121) and `engine/config/settings.py` (+64).
- **Those later changes are CEG product changes that EIE's seam has not been checked against.** `4bbd5bf` (#639, M16) refuses enriched batches while the two-writer contract is not live. `d5ab51d` (#630, D37) refuses a precedence-only startup over a served `line_provenance` domain. Tracking main would put them under the default seam and the L5-GUARD flags-off probe in the same step. Each deserves its own pin bump and its own deep run.
- **The repository's procedure does not say to track main.** L5-C (#455) re-pinned to "the gated CEG `main` commit", which is a commit named by the CTO's gate, not a standing rule to follow main.

## Procedure followed

This is the repository's own procedure, from L5-C (`docs/campaigns/last-mile-11-30-26/lanes/L5-C-plasticos-0-6-3.md`, Scope), the snapshot header in `tests/fixtures/ceg/plasticos.spec.yaml`, and M-L5C-PIN / M-CEG-SHA (`docs/campaigns/last-mile-11-30-26/DECISIONS.md`).

1. **The pin.** `tests/contracts/ceg_revision.py`: `CEG_REVISION` moves from `296082d` to `8e90ef0`.
2. **The snapshot.** In `tests/fixtures/ceg/plasticos.spec.yaml`, the bytes below the header are replaced with the target commit's `tests/fixtures/design_packs/plasticos/spec.yaml`. The header is kept; its `commit:` line names the target, and its `source sha256` is recomputed. The source bytes are unchanged (sha256 `94f6f11db73f`).
3. **The provenance.** `tests/fixtures/ceg/plasticos.spec.provenance.json`: `source_commit` names the target, `source_sha256` is unchanged, and `snapshot_sha256` is recomputed from the new snapshot. A script computed both digests; neither was typed.
4. **The pair record.** `tests/fixtures/ceg/plasticos.pair.json` was regenerated with the documented tool, `scripts/check_domain_compatibility.py`, using the same inputs as the record it replaces:
   - `--eie-spec` and `--eie-receipt`: the EIE PlasticOS 0.6.3 revision `55e337c916c0`. Its sha matches the old record's `eie_sha256`.
   - `--ceg-spec`: the target's design pack.
   - `--ceg-repo` and `--ceg-python`: a clean CEG checkout at the target, with a venv built by CEG's own `tools/deps/install_locked.sh runtime`.

   The tool exited 2, as before: compatibility passes, CEG's approval stays Unknown, and the record is diagnostic, not release-ready (L5-C). Against the old record, only `ceg_source_revision`, `observed_at` and the tool's temporary `spec_path` changed. `ceg_sha256`, `eie_sha256`, `ceg_validator_sha256`, `rule_set_sha256` and the whole compatibility section are identical.
5. **The retired tuple.** In `tests/contracts/test_native_yaml_integrity.py`, `296082d` is added to `retired`, following #364, which added that tuple and retired its predecessor pin. Workflows may not carry it.

## Validation done here (against a CEG checkout at the target)

| Check | Result |
|---|---|
| `make check` | exit 0: ruff, ruff format, mypy and the mypy ratchet all clean |
| `make test-fast` | exit 0: 4832 tests, 4831 passed, 1 skipped |
| `pytest tests/contracts` (`CEG_REPO`, `CEG_PYTHON`, `L9_CEG_NATIVE_*` set) | 1763 passed, 1 skipped (needs `L9_SEAM_CEG_ROOT`) |
| that skipped module, plus `test_ceg_revision_is_the_single_pin` and `test_cross_engine_domain_compatibility.py`, with `L9_SEAM_CEG_ROOT` set | 45 passed |
| `pytest tests/integration/*_pg.py` against a disposable `postgres:16-alpine` | 102 passed |

The target's full sha appears only in the four files the single-pin test allows.

NOT RUN here: the deep tier, meaning the two-writer seam and the converge e2e. That is the CTO's verification after merge.

## Observation outside this lane (not changed)

`docs/campaigns/eie-capability-realization-12-02-26/lanes/N2_RAIL_SYNC_CONTRACT.md` and the comment in `tests/e2e/gate_loop/compose.gate_loop.yml` say `SYNC_ENRICHED_EXTENSION_CAPTURE_ENABLED` is not a CEG setting at the pin, so the rail leaves it out. At `8e90ef0` it exists, as `sync_enriched_extension_capture_enabled`. If the gate_loop rail should exercise companion capture the way the CI seam's two-writer flags do, the rail's graph env needs that flag. That is outside N8's write paths and is left for the CTO.
