# W4: CEG proof of the Odoo-shaped observed association (tests first; mapping only after G3)

Brief-Kind: builder. Contract id: `cr3-w4-ceg-proof`. Repository: `Quantum-L9/cognitive.engine.graphs`, base `main` at
the G1 SHA. Branch: `agent/ceg/w4-observed-association-odoo-fixture`.

**Do not start before G0 and G2-CEG** (EXECUTION §1a; W4-S is tests only). W4-M additionally needs G3 and its own grant.

CEG owns graph interpretation, persistence and scoring (OD-14 §6). This unit changes **no engine code**. It proves that
the existing mechanism accepts the Odoo key shape, and, only after G3, adds the domain owner's declaration to the
plasticos design pack.

## W4-S: synthetic proof (tests only)

**Write paths:**
- `tests/unit/test_observed_association_odoo_shape.py` (new);
- one integration case under `tests/integration/`, following the testcontainers-neo4j pattern.

**Spec.**
- Build a **synthetic** tenant spec in the test, using the `tests/unit/test_tenant_mapping_identity.py:56-81` pattern.
  It declares:
  - node `Facility` with `refnamespace: res.partner`;
  - one DIRECTED, `managedby: sync` Facility→Facility edge;
  - one sync endpoint (`targetedge`, `fromnode: Facility`, `tonode: Facility`);
  - one `observedfrom: [{provider: odoo, fromobjecttype: res_partner, toobjecttype: res_partner, associationcategory: PLASTICOS_LOAD, associationtypeid: 1}]` (the golden fixture's key shape; proposed values, UP-9).
- The edge type name in this synthetic spec is a neutral test name (for example `TEST_OBSERVED_LINK`). It is not
  `TRANSACTED_WITH` or `EXCLUDED_FROM`, so the test asserts machinery and declares no product meaning (OD-14 §3).
- Use `tests/fixtures/domains/` (the neutral synthetic root, ADR-112) if a file is needed.

**Acceptance.** C01-C06 from [../ACCEPTANCE.md](../ACCEPTANCE.md):
- C01: one row with ids `res.partner:101` → `res.partner:202` gives `created_count == 1`.
- C02: replay gives `replayed_count == 1` and one edge.
- C03: a key that differs in any one field raises `ObservedAssociationRejectedError`, and the edge count is unchanged.
- C04: a missing `to` node is refused, with nothing written.
- C05: an id `101` (bare) or `crm.lead:101` is refused by `_ref_defect`.
- C06: tenant B's identical row leaves tenant A untouched.

Use the Enterprise test image for C02 (per-type uniqueness). Run `make test-unit`, `make lint` and
`make test-integration`.

## W4-M: plasticos mapping (only after G3; stacked on W4-S)

**Write paths:** `tests/fixtures/design_packs/plasticos/spec.yaml` plus tests.

**Spec.** Apply **exactly** the text the operator approved at G3 (UP-9, proposed values shown):
- Facility `refnamespace: res.partner`;
- a sync endpoint `targetedge: TRANSACTED_WITH`, `fromnode: Facility`, `tonode: Facility`, managed by sync;
- one `observedfrom` key, as in W4-S but on `TRANSACTED_WITH`.

G3 opens only after the CEG CTO has answered BLOCKERS P-11 (Louvain tenant scope) and P-12 (edgeless-facility score).
This unit changes no `engine/` code to answer them.

If G3 also confirmed the expiry meaning, record nothing extra here: `expires_at` is a row field, not spec.

Bump the pack version per `docs/contracts/DOMAIN_SPEC_VERSIONING.md`. The existing `TRANSACTED_WITH` edge, the Louvain
job and `community_match` are unchanged.

**Acceptance.**
- C07: the pack loads, and every existing plasticos pack test passes unedited.
- R12 and R13 evidence is recorded (observed values, not asserted ones).
- Facility ids `res.partner:<id>` satisfy the namespace.
- Report any existing fixture id that does not, as evidence for BLOCKERS P-4. Do not rewrite it.

## STOP AND ASK
- Any engine change in `engine/` (schema, generator, handlers or tenant_mapping), or a new edge, label or node type.
- Any CEG-side writer binding. It is not proposed (UP-6).
- `tests/fixtures/design_packs/plasticos/spec.yaml` before G3.

## PUBLISH
Use the [EXECUTION.md](../EXECUTION.md) §4 publication steps. Commit messages follow CEG's conventional-commit format
(`test:`, `docs:`). Report `CTO-STATUS: ready-to-merge <pr> <head sha>`.
