# N4: the deep tier's seam passes cannot start Gate

Lane N4, campaign `eie-capability-realization`. Builder branch: `agent/eie/n4-seam-gate-venv`, from `origin/main` `f6fe6e1`. Constellation.Gate is read-only and pinned at `9e4d943` (`GATE_SUBJECT_SHA` in `.github/workflows/ci.yml`).

## Spec (from the CTO brief)

- After the `Build peer virtualenvs` step, `constellation-gate/.venv` exists and imports `constellation_gate`.
- actionlint and every CI gate stay green.
- Write paths: `.github/workflows/ci.yml` (that step only) and this file. Gate is not changed.

## Evidence the CTO observed

Deep rerun `47062719644` on main `f6fe6e1`, after N1 and N3:

| Step | Result |
|---|---|
| Run the full catalog once | 5885 passed |
| Run Integration Tests | 312 passed, 0 errors (N1 confirmed in CI) |
| Seam pass: default | FAILED at setup of `tests/integration/test_l5_guard_seam.py::test_the_probe_reads_the_ceg_state_and_writes_nothing[flags-off]` |
| Seam pass: two-writer, converge e2e | skipped |

The failure: `RuntimeError: gate exited with 1 before becoming ready ... ModuleNotFoundError: No module named 'constellation_gate'`. The traceback shows Gate launched under uvicorn with EIE's `.venv/bin/python`.

## Root cause (verified at Gate `9e4d943`)

The seam pass reaches Gate through Gate's own harness. `tests/integration/test_l5_guard_seam.py:76` resolves `GATE_ROOT` from `L9_SEAM_GATE_ROOT`, which is set to `.../gate-peer/constellation-gate`, and loads that harness. In `constellation-gate/tests/e2e/seam/harness.py`:

- `GATE_ROOT = Path(__file__).resolve().parents[3]` (`:40`). That is the `constellation-gate` directory.
- `_venv_python(root)` (`:97-99`) returns `root/.venv/bin/python` only if that file exists.
- The harness picks Gate's interpreter at `:671` with `gate_python = _venv_python(GATE_ROOT) or Path(sys.executable)`. It never reads `L9_SEAM_GATE_PYTHON`.

In EIE's `ci.yml`, `Build peer virtualenvs` builds Gate's venv at `$gate/.venv`, which is the gate-peer repository root, one level above `constellation-gate`. So `constellation-gate/.venv/bin/python` does not exist, the harness falls back to `sys.executable` (EIE's `.venv`), and Gate cannot import its own package.

`Run Integration Tests` passed because `tests/integration/test_observed_relationship_producer.py:296` reads `L9_SEAM_GATE_PYTHON` itself. That variable points at `gate-peer/.venv/bin/python`. Only the harness-driven seam passes miss the interpreter.

## Change

In `Build peer virtualenvs`, right after the Gate venv is built and its import is verified:

1. `ln -sfn "$gate/.venv" "$gate/constellation-gate/.venv"`, so `GATE_ROOT/.venv/bin/python` resolves to the built venv.
2. `"$gate/constellation-gate/.venv/bin/python" -c "import constellation_gate.api.main, uvicorn"`, so the step fails right here if the harness path cannot import Gate.
3. One comment citing `harness.py:671` and `_venv_python`.

Nothing else in `ci.yml` changes. Gate is not changed. Open PR #500 also edits `ci.yml`, but not this step.

## Validation done here

- actionlint on `.github/workflows/ci.yml`: clean.
- The YAML parses.
- A venv reached through a symlinked `.venv` directory imports its editable package. I checked this in a scratch directory: an interpreter at `pkg/.venv/bin/python`, where `pkg/.venv` links to `../.venv`, imported a package installed in editable mode, with `sys.prefix` equal to the symlinked path. Python finds `pyvenv.cfg` through the unresolved path, so site-packages resolves.
- NOT RUN: the deep tier itself. It runs only on a Core-scheduled dispatch. The CTO re-dispatches it after merge.
