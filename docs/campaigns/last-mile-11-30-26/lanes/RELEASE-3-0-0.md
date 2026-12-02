# Lane RELEASE-3-0-0 — the 3.0.0 release (G1 + G2)

- Implements: GAP-RANK (G1 + G2), VERSION, REL-DRAFTS, K8S-DEFER,
  DEPLOY-PROFILE (iv) ([`../DECISIONS.md`](../DECISIONS.md))
- Status: specced; built LAST and only on the master's GATE
- Merge method: squash, off `main`, not stacked
- No tag: the master tags on GATE

## Objective

Cut EIE 3.0.0: the application and API contract versions move together, the
changelog records what breaks, and nothing in `infra/k8s/**` moves.

## Dependencies (all merged first)

#473 (L5-GUARD), L10-c4, #455 (L5-C), L10-b2 and L5-C-F1; then the master's
GATE.

## Scope

1. Version 3.0.0 in:
   - `pyproject.toml:8`
   - `app/__init__.py:1`
   - `app/main.py:188`, `:216`, `:502`, `:554`
   - `app/models/schemas.py:378`, `:413`
   - `docs/INVARIANTS.md:17`, `docs/FILE_INDEX_FOR_AGENTS.md:17`
   - the tests that assert the version: `tests/test_api.py`,
     `tests/services/test_gate_registration.py`,
     `tests/contracts/tier2/test_l9_contract_runtime_bootstrap.py`
2. `docs/contracts/api/openapi.yaml` `:4` and `:12` set to 3.0.0 in lockstep,
   with its row in the `docs/contracts/VERSIONING.md` table.
3. One line in `docs/contracts/VERSIONING.md` forbidding an independent
   contract-version bump.
4. `CHANGELOG.md`: `[Unreleased]` becomes `[3.0.0] — <date>`, with a
   **BREAKING** section listing every item in VERSION, including the missing
   #337 entry and the order-A deploy condition (M-ORDER-A), and the Odoo
   consumer notice as a deploy note.
5. A statement that migrations stay expand-only while the deployment profile's
   `automatic_rollback` is `true` (DEPLOY-PROFILE iv).
6. Delete the duplicate v0.0.1 release-drafter drafts (REL-DRAFTS).
7. EnrichResponse.graph_sync optional field + openapi + x-returns note
   (ENRICH-GRAPH-SKIP caller visibility). The field's values distinguish a
   graph write that was skipped under ENRICH-GRAPH-SKIP from one that was
   sent and from one that does not apply; the lane defines those values in
   the model, the OpenAPI document and the `x-returns` note together.

## Excluded

- `infra/k8s/helm/enrichment-api/Chart.yaml` and
  `infra/k8s/kustomize/base/deployment.yaml` (K8S-DEFER).
- Any tag.

## Exclusive paths

The files in Scope 1–5, plus the GitHub release drafts in 6.

## Acceptance

- Every listed occurrence reads 3.0.0; the two `infra/k8s` files are
  unchanged.
- The OpenAPI lockstep test and the version-asserting tests pass.
- CHANGELOG BREAKING section complete against VERSION.
- CI green; independent audit PASS at the final head; then the master's GATE.
