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

## 4. Probe rows carry the EIE writer marker (CTO DIRECTIVE N10)

With the abort gone, the full catalog ran end to end at `8879a29` (CTO run
`20261203T161525Z`: F-A1-05 `MITIGATED`, P11 `NOT_RUN`, no stack-unusable). P17 and P19
then failed on a rail-probe defect. #509 turned on CEG's two-writer flags in the rail, and
the TEST_ONLY plasticos Facility declares `line_provenance`, so CEG's writer admission
(CEG `engine/sync/row_contract.py` `_row_refusal`) refuses a Facility row without the
marker (`line_provenance_absent`), and a keyed line item without a `provenance` equal to
it (`item_provenance_absent`), before the type check or the write. EIE stamps both as
`enriched` on every row it sends (`app/engines/sync_field_set.py` `label`); the driver's
hand-built rows did not.

`rail.py` `eie_writer_row` stamps a hand-built plasticos Facility row the way EIE does:
`line_provenance: enriched` on the row, `provenance: enriched` on each
`processed_polymers` item. It is applied to every hand-built Facility sync row: P17's two
rows (the wrong-typed `min_density` stays, so P17 measures the type refusal), P19's row
(so P19 measures idempotent delivery), and the `c_match` seed rows from
`vectors/sync_rows.json`. The driver's `policy_matrix` sync probe row carries the marker
too. No check changed. P05, P22 and P30 are synthneutral Station rows and wait on the CEG
pack's `line_provenance` declaration (CEG campaign).

CTO rail rerun at `8da35ff` (cases `sync_rejects`, `registration`): P17 PASS, F-A1-05
`MITIGATED`, P11 `NOT_RUN`, but P19 still failed: both deliveries `SyncRowRejectedError`,
edge count 0. Cause, from CEG `8e90ef0`: with provenance precedence on, the Facility's
declared int `sync_version` is the stale-write guard and every row must carry it
(`row_contract.py` `_walk_row` / `version_defects`); the probe rows had none. P17's PASS
was partly that same missing-version defect. `eie_writer_row` now also sets an int
`sync_version` (`PROBE_SYNC_VERSION = 1` unless the row names one), and so does the
driver's policy probe row. Both P19 deliveries carry the same version, and an equal version
is not stale (`generator.py`: `row.node.sync_version < n.sync_version`), so the second
delivery is written idempotently.

Checked against CEG `8e90ef0`'s own `SyncRowContract` on the TEST_ONLY plasticos
`/v1/sync/facilities` endpoint, with the rail's three CEG flags, writer node
`enrichment-engine`:

| Rows | `defects` | writer refusals |
|---|---|---|
| P19 as at `8da35ff` | `row 0 sync_version: expected int (required by the stale-write guard), got missing` | none |
| P19 now | none; projects one `processed_polymers` line `{code: PP, line_id, direction, form, provenance: enriched}` | none |
| P17 now | `row 1 min_density: expected float, got string` only | none |

## Evidence

Branch `agent/eie/n10-closeout-fixes` from `origin/main` `73fcb39`.

| Item | Proof | Local result |
|---|---|---|
| 1 | Row text against `openapi.yaml` (`nullable: true`) and `resolution_echo` | doc only |
| 2 | `tests/ci/test_gitleaks_config_contract.py` reads Core at the pinned commit | 58 passed |
| 3 | `tests/e2e/gate_loop/test_rail_harness.py`: `c_registration` with every probe stubbed under static registration gives `MITIGATED` and `NOT_RUN`, and three refused registers raise nothing; a refused restore over a changed `internal_url` or action set still raises `StackUnusableError`; `restore_failure` table; the 200 + 502 + worker-403 path stays `WITNESSED`, and a 200 collision is still a PASS/FAIL candidate; a 403 without `registration_static`, or a changed registry, is never `MITIGATED` | 51 passed |
| 3, real rail | `rail.py run --cases registration` against Gate `9e4d943` staging | CTO run `20261203T161525Z` at `8879a29`: F-A1-05 `MITIGATED`, P11 `NOT_RUN`, catalog ran end to end |
| 4 | `test_rail_harness.py`: `eie_writer_row` stamps the row and every line item without mutating the source; the rows `c_sync_rejects` sends (two P17, P19 twice) and the `c_match` seed rows all carry the marker; the driver's `tp-policy-probe` row carries it (read from source) | 56 passed |
| 4, real rail | P17 and P19 on the rail | CTO rerun at `8da35ff`: P17 PASS, P19 FAIL (`sync_version` missing, fixed above); the rerun at the new head is the CTO's (no rail in this container) |

`make check` passes. The static Gate's `graph` registration must equal `GRAPH_REG` for the
restore to be accepted; the real rail run confirms or refutes that.
