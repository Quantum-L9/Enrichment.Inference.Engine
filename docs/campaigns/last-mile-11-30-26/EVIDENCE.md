# Evidence

## Merge commits on `main`

| PR | Lane | Head | Merge commit |
|---|---|---|---|
| #432 | L5-B | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | `040dcee655364c612b844a0022114242de192634` |
| #435 | L5-D | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | `83f5dc388a76c45e6664e1b83433a546a615273c` |
| #436 | L5-A3 | `9797da85f20f5936f871c562e1b8496083598f38` | `2be0d2c72c308c098dac136a0ab49ccd5f607677` |

## CI runs on the ready-to-merge heads (GitHub Actions run ids)

| Head | Runs |
|---|---|
| `0d8d717` (#432) | CI Pipeline 46534362616; PR Pipeline (Full Gate) 46534362362 |
| `8815951` (#433) | CI Pipeline 46529060082; Organization CI (Core) 46529060184 |
| `3f81dc8` (#435) | CI Pipeline 46536694671; PR Pipeline (Full Gate) 46536694486 |
| `9797da8` (#436) | PR Pipeline (Full Gate) 46535939006; Organization CI (Core) 46535939403 |

## Combined-revision proofs (run by the EIE CTO)

Method: a local clone of EIE `main` with the listed heads merged (merge
commits local only, never pushed); `make check`; then
`pytest tests/unit tests/contracts tests/integration/test_cross_engine_native_release.py tests/integration/test_live_ceg_typed_row_contract.py`
with `CEG_REPO` and `CEG_PYTHON` set to a CEG `main` checkout and its own
virtual environment. The full local `make test` is NOT_RUN (governance gate;
accepted by the master, M-MERGE).

| Date | Revision | CEG | Result |
|---|---|---|---|
| 2026-11-30 | `main` `0220872` + #433 `8815951` + #432 `20afbfb` | `baf2859` (first run without `CEG_PYTHON`) | check pass; 3424 passed, 11 skipped, 1 failed (N-1, identical on `main`) |
| 2026-11-30 | `main` `0220872` + #432 `0d8d717` + #434 `c8418a4` (contains #433) + #435 `3f81dc8` + #436 `9797da8` (local merge `b9d0ef6`) | `baf2859` with `CEG_PYTHON` | check pass; 3546 passed, 1 skipped (hosted-only `test_native_yaml_integrity`), 5 failed (N-1, identical on `main`) |
| 2026-11-30 | unmodified `main` `0220872` | `baf2859` with `CEG_PYTHON` | the same 5 tests fail (baseline for N-1) |

| 2026-12-01 | #434 head `a4e9fe3` (contains `main` `2be0d2c` and #433 `8815951`; fast-forward, no local merge) | `baf2859` with `CEG_PYTHON` | check pass; 3555 passed, 1 skipped (hosted-only), 5 failed (N-1, identical on `main`) |

CI on #434 head `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5`: CI Pipeline
46547750177, PR Pipeline (Full Gate) 46547749930, Organization CI (Core)
46547750153, all success.
