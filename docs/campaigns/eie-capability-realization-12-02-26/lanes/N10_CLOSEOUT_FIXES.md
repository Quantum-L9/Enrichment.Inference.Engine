# N10 Close-out fixes

Campaign `eie-capability-realization` · lane N10 · operator decision D11 (2026-12-03): land
all three; the CTO merges when green. No product code; nothing skipped, xfailed or weakened.

## 1. `resolution.cartridge_sha256` may be null

`docs/contracts/converge/response.v2.md` §10.1 typed `cartridge_sha256` as `string`. The
code and `docs/contracts/api/openapi.yaml` (`cartridge_sha256: {type: string, nullable: true}`)
already say otherwise. The row now reads: type `string or null`, always present, the digest
of the published `spec.yaml` bytes served, or null when the revision served is unpublished.
In `local`, `dev` and `test` the reader serves the checked-in cartridge unpublished when the
tenant has no `current.json` and the reader has not taken the published path for it earlier
in the process (a refused `current.json` counts) (`app/main.py`
`require_published`; `app/engines/domain_yaml_reader.py` `load`), and
`app/engines/converge_request_v2.py` `resolution_echo` echoes its `None` digest. No doc-contract test pins this row's text.

## 2. Pin the Core gitleaks ref

`tests/ci/test_gitleaks_config_contract.py` read Core's `org-ci.yml` from the floating
branch `main` (the L1b finding). Its default is now the Core commit
`cf4c06c3152a72de04b6324f6b8630288609fe91`, the tip of `Quantum-L9/l9-ci-core` `main` by
`git ls-remote` when this branch was cut. One comment line says the pin is bumped
deliberately when Core's gitleaks rules change. `L9_CI_CORE_GITLEAKS_REF` still overrides.

## 3. Rail `registration` case under static registration

The rail's Gate runs `L9_ENVIRONMENT=staging` (`tests/e2e/gate_loop/compose.gate_loop.yml`).
At the Gate pin `9e4d943`, staging refuses `POST /v1/admin/register` with 403
`detail.code: registration_static`, before the token, body or registry are read
(Constellation.Gate `constellation-gate/src/constellation_gate/api/main.py:211-230`,
`config/settings.py:607-616`). So the hijack is refused, the restore is refused too, and
`c_registration` raised `StackUnusableError` although the registry never changed. That
aborted the whole catalog.

Changes in `tests/e2e/gate_loop/rail.py`, as pure functions beside `c_registration`:

- `restore_failure`: after the case, the `graph` registration must equal `GRAPH_REG`
  (actions and `internal_url`). A restore answered with anything but 200/201 is accepted
  only when it does; otherwise the case still raises `StackUnusableError`. The URL is read
  only after the action set matched, so a wrong action set stops the run as before; a URL
  read that fails also stops it.
- `registration_verdicts`, F-A1-05: `WITNESSED` exactly as before for a Gate that accepts the
  repoint and dispatches to the replacement. When the hijack got 403 `registration_static`
  and the registry read right after it is unchanged, the verdict is `MITIGATED`, and the
  reason cites Gate's interim fix and keeps the owner line: registration is still not bound
  to the node key. Otherwise `NOT_WITNESSED`.
- `registration_verdicts`, P11-owner-collision: when the collision register got
  `registration_static`, `NOT_RUN` with "not exercisable: registration is static in this
  environment", never PASS or FAIL. Otherwise it goes through `verdict()` as before.
- `tests/e2e/gate_loop/test_gate_loop.py` `test_witness_evaluated` accepts `MITIGATED` as an
  evaluated witness, next to `WITNESSED` and `NOT_WITNESSED`. A witness that did not run
  still fails. `test_case` is unchanged: P11's `NOT_RUN` fails it, as every non-PASS does.

No compose file changed.

## Evidence

Branch `agent/eie/n10-closeout-fixes` from `origin/main` `73fcb39`.

| Item | Proof | Local result |
|---|---|---|
| 1 | Row text against `openapi.yaml` (`nullable: true`) and `resolution_echo` | doc only |
| 2 | `tests/ci/test_gitleaks_config_contract.py` reads Core at the pinned commit | 58 passed |
| 3 | `tests/e2e/gate_loop/test_rail_harness.py`: `c_registration` with every probe stubbed under static registration gives `MITIGATED` and `NOT_RUN`, and three refused registers raise nothing; a refused restore over a changed `internal_url` or action set still raises `StackUnusableError`; `restore_failure` table; the 200 + 502 + worker-403 path stays `WITNESSED`, and a 200 collision is still a PASS/FAIL candidate; a 403 without `registration_static`, or a changed registry, is never `MITIGATED` | 51 passed |
| 3, real rail | `rail.py run --cases registration` against Gate `9e4d943` staging | **NOT RUN** here (no rail in this container); the CTO runs it before merge |

`make check` passes. The static Gate's `graph` registration must equal `GRAPH_REG` for the
restore to be accepted; the real rail run confirms or refutes that.
