# Combined rail receipt: EIE 627805f

Receipt of the combined proof run on the e2e gate_loop rail, filed for the capability-realization campaign. The seven JSON files are the run's raw outputs, committed byte for byte. An eighth, `S03.json`, is withheld (see below). This file states what they cover and what they do not.

## Integrated heads

| Component | Head |
|---|---|
| EIE | `627805f` |
| Gate | `9e4d943` |
| CEG | `296082d` |
| Signing profile | `ed25519` |
| Gate_SDK | `1.3.4` |

The images and the signing algorithm each service observed are in `release_set.json` and `summary.json`.

## Run

The CTO ran it at 2026-12-03 07:04Z (stamp `20261203T070438Z`) with these cases (`GL_CASES`): `sweep_consumer`, `converge_plasticos`, `converge_synthneutral` and `ceg_down`.

## Verdicts

| Probe | Verdict | File |
|---|---|---|
| S03 | PASS | `summary.json` (`S03.json` withheld, see below) |
| P07 | PASS | `P07.json` |
| P18 | PASS | `P18.json` |
| P14 | PASS | `P14.json` |
| P05 | **FAIL** | `P05.json` |

`leak_check` is clean (`summary.json`).

## S03.json is withheld

`S03.json` is not in this directory. The gitleaks `generic-api-key` rule matches the rail's generated sweep idempotency key in that file (a `gl-sweep-<hex>` test value under a field named `key`, not a credential). Rather than add a scan exemption or redact the value, the file is left out.

- The S03 verdict, PASS, is carried by `summary.json` (`"probe verdict PASS"`). That file holds the verdict only.
- The probe detail was reported by the CTO from the original file, and is not verifiable from the files committed here: `sweep_id` `36140d047ea35492b30126ca31a02952`, `results` 2, `pages` 1, `launcher_rc` 0.
- The original `S03.json` is retained in the CTO's rail evidence at `evidence/20261203T070438Z-ed25519`.

## P05 is a known cross-repo item (both halves)

P05 failed: no row reached CEG, and the child list was stored as a node property (a stringified map) with no typed edge. The fix spans two repositories, and neither half alone is enough (`lanes/N2_RAIL_SYNC_CONTRACT.md`):

1. **CEG:** the synthneutral `Station` needs `line_provenance` in the CEG `TEST_ONLY` pack, plus a CEG pin bump.
2. **EIE:** `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml` must declare the same `line_provenance` under `Station`. It does not today. Without it EIE does not stamp the writer marker, and CEG refuses each live row with `line_provenance_absent`.

See [`lanes/N2_RAIL_SYNC_CONTRACT.md`](../../lanes/N2_RAIL_SYNC_CONTRACT.md) and #511. P05 stays unproven until both halves land and the rail is re-run.

## What this receipt does not cover

The full-catalog rail run aborted at the `registration` case: Gate refused CEG's re-registration with HTTP 403. The other cases of that run are therefore not covered by this receipt. Only the four cases named under Run, and the verdicts above, are evidenced here.
