# N22: conflict carrier v1, cross-engine rail proof (D16)

Lane N22, campaign `eie-capability-realization-ii`. Builder branch `agent/eie/n22-conflict-marker-rail`, from `origin/main` `856901f8` (includes N20 #544). The CEG side is M2-L5B, merged as CEG main `576b2df6` (CEG #664). Its hand-off is CEG `docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L5B/EVIDENCE.md`, § "Rail hand-off". This doc cites CEG commits at 12 characters or fewer.

## Pins (CTO ANSWER, 2026-12-04)

- **Global pin.** `tests/contracts/ceg_revision.py` stays on `f356d574`. CEG main `576b2df6` does not contain #662's W4-S tests, and the W5-S peer coverage depends on them. It moves to a CEG main commit only after #662 merges.
- **Case pin.** The rail case alone is pinned to CEG `576b2df6`, as the case's own constant `CONFLICT_MARKER_CEG_REVISION`. The harness builds one CEG image per rail run, so it cannot run per-case CEG revisions. The case therefore reads the running graph image's revision label: on any other revision it is NOT_RUN with a stated reason. It runs on a test-only rail whose CEG checkout and image are `576b2df6`, and the PR records that run.

## Rail fixtures (rail only; never production config)

- **CEG graph service** (`compose.gate_loop.yml`). These flags are added as explicit env entries:
  - `SYNC_CONFLICT_MARKER_ENABLED: "true"`;
  - `MATCH_CONSUMER_CONTRACT_ENABLED: "true"`, which is CEG's default, set explicitly because the projection flag requires it;
  - `MATCH_CONSUMER_CONFLICTING_EVIDENCE_ENABLED: "true"`.

  The two-writer set CEG's validator requires is already on the rail: precedence, declared projection, scoped line delete and the writer map. A CEG image older than M2-L5B ignores these names, because it has no such settings.
- **EIE** (`compose.gate_loop.yml` enrichment-engine): `L9_GRAPH_CONFLICT_MARKER_ENABLED: ${GL_EIE_CONFLICT_MARKER:-false}`. It is off by default, so every other case runs as today. The case recreates the EIE container with it on for the positive steps, then restores it to off. A restore that fails is `StackUnusableError`.
- **Rail cartridge** (`cartridges/synthneutral/spec.yaml`). It declares `compliance: {pii: {fields: []}}`, so EIE knows the Station fields are non-PII and sends candidates (N20 Q2). CEG's synthneutral pack declares no PII either. The cartridge's new sha256 is reported in the PR.

## Case `conflict_marker_v1` (rail.py; through Gate only)

**Subject.** A fresh Station per run, `st-cm-<run>`. Its observed facts come from the rail observed-writer fixture `obsw-gl` (node `odoo-plasticos-sync`, N16): `title`, `max_load` 500, `band` `"B-obs"`, and an observed `HANDLES K1` line, at observed `sync_version` 1.

**The conflict.** A v2 converge (`eie.converge.request/v2`), sent `odoo-gl` through Gate:
- cartridge `synthneutral` 0.1.0, node `Station`, subject `{type: station}`, target `band`;
- two observations of `band` that disagree, each with a consumer-stated confidence (`"B-x"` at 0.6 and `"B-y"` at 0.4).

EIE's `field_evidence` makes `band` `conflicting`. It is not admitted, so EIE sends no value. With the carrier on, the row carries:
- `band_state: conflicting`;
- `band_conflict` with the observation candidates (source `observation`), plus the run's own claim when the deterministic provider answered `band` (source `claim`);
- `line_provenance: enriched` and EIE's `sync_version`.

| Id | Step | Asserted |
|---|---|---|
| CM-NEG | EIE carrier **off**: the conflict converge | the converge completed; the Station reads back exactly as the fixture wrote it: `band` `"B-obs"` / `observed`, and no `band_state` or `band_conflict` (no marker sent, graph unchanged) |
| CM-1 | EIE carrier **on**: the same converge | EIE's graph leg is synced, which means CEG's ack settled the row; readback `band_state` = `conflicting`; `band_conflict` holds the candidates as sent (2-8, sources mapped); `band` `"B-obs"` / `observed` unchanged |
| CM-2 | consumer `match` through Gate (`kind_code K1`) | the Station's row lists `band` in `conflicting_evidence`; its score and its rank among the run's stations equal the pre-conflict match taken at setup |
| CM-3 | a later v2 converge with target `band` and no observations, so `band` is known; EIE's row is enriched at a higher `sync_version` and carries no `band_state` | readback: `band_state` and `band_conflict` are gone (known); `band` `"B-obs"` / `observed` unchanged (precedence) |
| CM-4 | `F_state: unknown` | NOT OBSERVABLE ON RAIL, UNKNOWN (Q-A below). The case records it under `not_observable_on_rail` and has no case id. |

## Harness tests

`test_rail_harness.py` covers:
- the v2 conflict payload's shape;
- the case pin: NOT_RUN on another CEG revision;
- the EIE toggle restoring the flag to off, with `StackUnusableError` when that fails;
- the requirement tables per step;
- the readback parser for `band_conflict` (CEG stores canonical JSON).

## Rail evidence (2026-12-04)

Run `20261204T053930Z-ed25519`, `--cases conflict_marker_v1`. The rail was a test-only checkout per the case pin. Images: CEG `576b2df6`, EIE `856901f8` (main, N20 included) plus this branch's rail files, Gate `9e4d943`. Leak check clean. Result: **CM-NEG, CM-1, CM-2, CM-3 PASS.**

- **Stations.** `st-cm-96bf6b` was contested and `st-cmp-96bf6b` was plain.
- **CM-NEG.** Carrier off. The converge completed, and the Station reads `band` `"B-obs"` / `observed`, with no state and no conflict.
- **CM-1.** Carrier on. The graph leg synced. The Station reads `band_state` `conflicting`, and `band_conflict` holds these candidates:
  - `B-x` 0.6 `observation`;
  - `B-y` 0.4 `observation`;
  - the provider's `det:band:…` 0.95 `claim`;
  - `evidence_ref` null.

  `band` stays `"B-obs"` / `observed`.
- **CM-2.** Matching `kind_code K1` gives the same order before and after, contested then plain. The scores are also the same: 0.4499 and 0.4130. The contested row's `conflicting_evidence` lists `band` with the same three candidates, and the plain row lists none.
- **CM-3.** A converge with no observations ran. The graph leg synced, the state and conflict are gone, and `band` stays `"B-obs"` / `observed`.
- **Restore.** After the case, the EIE container's `L9_GRAPH_CONFLICT_MARKER_ENABLED` reads `false`.

Run 1 (`20261204T053118Z`) failed every step on a defect in the case: the v2 payload left out `object_type`, a v1 member that v2 still carries. EIE refused the payload, so no converge completed. Fixed in `2f19c7f2`. No product change.

## Review and audit (2026-12-04 to 12-06)

- **Codex P2.** CM-1's `cm_conflict_carries` now requires well-formed candidates, and the observation (value, confidence) pairs as sent (`78871f24`).
- **Auditor finding (`57dc0378`).** CM-3 counts a clearing only of a marker CM-1 read back as stored: state `conflicting`, with the candidates as sent. The auditor's test passes unedited (`73db6ea9`).
- **N20 unit test decoupled from the rail fixture.** `tests/unit/test_n20_conflict_marker.py` read this rail cartridge, so the new `compliance.pii.fields: []` broke its Q2 state-only assertion.
  - Per the CTO ANSWER, it now reads `tests/fixtures/n20_synthneutral_no_pii.spec.yaml`. That file is a frozen copy of the rail cartridge as of EIE main `a5fd64ca`, before #549, with no `compliance.pii`.
  - No assertion is changed. N20's Q2 contract, "no PII declaration, state only", stays tested.
  - The change only decouples the unit test from the rail fixture.

## Residuals

- **CM-4 (`F_state: unknown`): NOT OBSERVABLE ON RAIL, UNKNOWN.** Accepted in the CTO ANSWER (Q-A).
  - The rail's deterministic provider never yields `unknown` for a requested field.
  - The only run that leaves fields unknown is budget-exhausted. Such a run is degraded and EIE never syncs it.
  - A stand-in writer signing as EIE would prove nothing about EIE.
  - CEG-side proof: CEG M2-L5B's L5B-4 integration test, which covers storing `unknown` as an annotation that never clears an observed value.
  - A rail provider mode that can yield `unknown` is out of this lane.

## CTO-QUESTION (open)

- **Q-B (fixtures).** The case changes the protected rail compose file (`compose.gate_loop.yml`) by exactly four env entries, and nothing else:
  - three on the CEG graph service: `SYNC_CONFLICT_MARKER_ENABLED`, `MATCH_CONSUMER_CONTRACT_ENABLED` and `MATCH_CONSUMER_CONFLICTING_EVIDENCE_ENABLED`, all `"true"`;
  - one on EIE: `L9_GRAPH_CONFLICT_MARKER_ENABLED: ${GL_EIE_CONFLICT_MARKER:-false}`.

  Confirm that "flags on the rail only" covers exactly these.
