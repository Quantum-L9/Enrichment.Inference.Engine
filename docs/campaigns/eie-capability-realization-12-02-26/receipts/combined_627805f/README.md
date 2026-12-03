# Combined rail receipt: EIE 627805f

Receipt of the combined proof run on the e2e gate_loop rail, filed for the capability-realization campaign. The files here are the run's raw JSON outputs, committed byte for byte, except three that are withheld (see below). This file states what they cover and what they do not.

## Integrated heads

The release set, in short form (12-hex revision prefixes; the image ids are sha256 digests, not git revisions):

| Service | Revision | Image id | Observed signing algorithm |
|---|---|---|---|
| EIE | `627805f25d48` | `sha256:b2e5888fd213f2b7a360f8511fb51949ac50a79240c56267bb54e765b81e3347` | `ed25519` |
| Gate | `9e4d94313c5b` | `sha256:cd704f65593cae03bb48dd9537e879e0d3455f2058d1d93e8119162f4b2f5742` | `ed25519` |
| CEG | `296082d69f7c` | `sha256:01926e082a79475e1aa9165c26ceb21e124212c4441c541fbe0b78ffe12235e6` | `ed25519` |

Requested profile: `ed25519`. Gate_SDK `1.3.4`.

## Run

The CTO ran it at 2026-12-03 07:04Z (stamp `20261203T070438Z`) with these cases (`GL_CASES`): `sweep_consumer`, `converge_plasticos`, `converge_synthneutral` and `ceg_down`.

## Verdicts

| Probe | Verdict | Where |
|---|---|---|
| S03 | PASS | withheld (below); verdict recorded here |
| P07 | PASS | `P07.json` |
| P18 | PASS | `P18.json` |
| P14 | PASS | `P14.json` |
| P05 | **FAIL** | `P05.json` |

`leak_check` is `clean` and the run did not abort (`aborted` is `None`); both are recorded here from the run's `summary.json`, which is withheld.

## Withheld files

Three of the run's outputs are not in this directory. Each is retained in the CTO's rail evidence at `evidence/20261203T070438Z-ed25519`.

- **`S03.json`:** the gitleaks `generic-api-key` rule matches the rail's generated sweep idempotency key (a `gl-sweep-<hex>` test value, not a credential). The S03 verdict is PASS. The probe detail below was reported by the CTO from the original file and is not verifiable from the files committed here: `sweep_id` `36140d047ea35492b30126ca31a02952`, `results` 2, `pages` 1, `launcher_rc` 0.
- **`release_set.json` and `summary.json`:** both carry the full 40-hex EIE, Gate and CEG revisions. Only `tests/contracts/ceg_revision.py` may hold the full CEG revision (`test_ceg_revision_is_the_single_pin`), so a pin bump cannot miss a copy. The short release set above replaces them. `summary.json` is also the only record of the S03 verdict, `leak_check` and `aborted` in machine form; those are stated in this README instead.

## P05 is a known cross-repo item (both halves)

P05 failed: no row reached CEG, and the child list was stored as a node property (a stringified map) with no typed edge. The fix spans two repositories, and neither half alone is enough (`lanes/N2_RAIL_SYNC_CONTRACT.md`):

1. **CEG:** the synthneutral `Station` needs `line_provenance` in the CEG `TEST_ONLY` pack, plus a CEG pin bump.
2. **EIE:** `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml` must declare the same `line_provenance` under `Station`. It does not today. Without it EIE does not stamp the writer marker, and CEG refuses each live row with `line_provenance_absent`.

See [`lanes/N2_RAIL_SYNC_CONTRACT.md`](../../lanes/N2_RAIL_SYNC_CONTRACT.md) and #511. P05 stays unproven until both halves land and the rail is re-run.

## What this receipt does not cover

The full-catalog rail run aborted at the `registration` case: Gate refused CEG's re-registration with HTTP 403. The other cases of that run are therefore not covered by this receipt. Only the four cases named under Run, and the verdicts above, are evidenced here.
