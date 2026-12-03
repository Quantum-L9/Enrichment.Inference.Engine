# N1 Nightly deep-tier seam fixture repair

Lane N1, campaign `eie-capability-realization`. Builder brief from the CTO,
committed verbatim below (EVIDENCE, OBJECTIVE, SPEC), followed by the builder's
evidence.

## EVIDENCE

- The nightly deep dispatch (CI Pipeline, `workflow_dispatch`, daily around 07:20 UTC) has failed every day since 2026-11-23.
- Latest run: 46913261505 on main `9804a49`, job 143574407490 "Integration Tests (Redis + Neo4j Enterprise + Gate/CEG peers)", step "Run Integration Tests". Result: `276 passed, 16 errors`.
- All 16 are setup errors in `tests/integration/test_observed_relationship_producer.py`, at the module fixture `seam` (lines 585-614): `AssertionError: node sync failed for it-observed-cave: {'ok': False, 'results': [False, False, False]}`.
- The EIE log says `graph_sync_refused_identity_only_row ... reason=identity_only_row fix='a sync row must carry a value beyond the identity; an empty field set creates no intent (graph_sync_intents.md *Empty field set*)'`.
- The seed op in the harness script (around lines 151-157) calls `router.notify_graph_sync(tenant, id, {id_property: id}, node_label=...)`, which is identity only.
- Cause: #498 (EMPTY-CONVERGE, `a1cc834`) made graph sync refuse identity-only rows (`app/engines/packet_router.py:377`, `:2522`), and that is the documented contract. #501 (OBS-PRODUCER-REGISTRY, `9804a49`) left this fixture seeding identity-only rows.
- Classification: fixture defect. The contract is correct; the seed must carry a real declared field.
- Because this step fails, the per-configuration seam passes after it (L5-GUARD, two-writer; see #492) never run. Repairing N1 restores them to the nightly.

## OBJECTIVE

Make the seam fixture seed each node with at least one non-identity property that the test domain's spec declares for that label. Use the tenant domain YAML the module builds (`domains_root`, `eie_domains_root`, and the vocabularies). Seed rows must then pass graph sync as real intents.

What must not change:
- Do not weaken the identity-only refusal.
- Do not skip, xfail or ignore any test.
- Do not change product code. If product code is genuinely wrong, raise a CTO-QUESTION with the evidence.

Keep `test_e2e_a_node_id_outside_the_declared_namespace_is_never_created` (around line 796) meaningful. Its single raw-id seed must still be refused for the namespace reason it asserts, not for being identity-only. Give it the same non-identity field, so the refusal it measures is CEG's namespace refusal.

## SPEC

- `docs/campaigns/eie-capability-realization-12-02-26/lanes/N1_NIGHTLY_DEEP_SEED.md`
- The `seam` fixture seeds every subject and object node with at least one declared non-identity property, and each seed result is True.
- The namespace test still asserts that CEG refused the raw provider id and created zero nodes, and its seed row is not identity-only.
- The identity-only refusal in `app/engines/packet_router.py` is unchanged, and no test is skipped, ignored or xfailed.
- If Docker and the peer images are available in your container, `tests/integration/test_observed_relationship_producer.py` passes under the deep-tier configuration (`make test-deep`, or the CI step's environment). If they are not, write CTO-BLOCKER with the exact error, and prove the seed rows pass the identity-only check with a unit-level call to the same `notify_graph_sync` path.
- `make test-fast` and `make check` pass at the PR's head.

## Evidence

Builder, branch `agent/eie/n1-nightly-deep-seed` from `origin/main` `ed9eecb`.

**Reproduced.** Job 143574407490, step "Run Integration Tests":
`276 passed, 1 warning, 16 errors in 84.02s`. All 16 errors are
`AssertionError: node sync failed for it-observed-cave: {'ok': False, 'results': [False, False, False], ...}`
at the `seam` fixture. The EIE log has `graph_sync_refused_identity_only_row`
for `it.cave:71000001`, `it.cave:71000002`, and so on.

**Where the refusal is decided.** `PacketRouter.notify_graph_sync` resolves
the label's contract (`resolve_graph_sync_contract`,
`app/engines/packet_router.py:254-302`). That contract's `row_schema` is every
non-`evidenceonly` property the tenant spec declares for the node
(`row_properties`, `app/engines/spec_types.py:437-447`). The router projects the
row (`project_graph_sync_row`, `packet_router.py:1372`) and refuses it when
`projection.identity_only` is true (`packet_router.py:2578-2580`). A seed row
therefore needs a value for a property the module-built spec declares for that
label, of the declared type.

**Declared properties at the nightly's CEG pin** (`296082d`, the
`ceg_pin` checkout in run 46913261505). These are the four seeded labels in
`tests/fixtures/domains/{cheese-aging,orbital-logistics}/spec.yaml`:

| Tenant | Label | Declared beyond the id | Seed value |
|---|---|---|---|
| it-observed-cave | AgingCave | `humidity_pct` float, `washed_rind_programme` bool, `turnover_days` int | `humidity_pct: 85.0` |
| it-observed-cave | Affineur | **none** (only `affineur_id`) | `display_name: "SYNTHETIC affineur"`, declared by the module spec |
| it-observed-orbit | OrbitalDepot | `docking_ports` int, `reliability` float, and others | `docking_ports: 4` |
| it-observed-orbit | PropellantGrade | `purity` float | `purity: 0.99` |

**Decision (lane-local).** CEG's synthetic `cheese-aging` spec declares
nothing on `Affineur` except its id, so no seed row for the object node could
carry a declared non-identity value. The module already builds its own tenant
specs from CEG's fixtures: it adds endpoints, ref namespaces, the observed
mapping and relevance, and drops childsync fields. It now also declares one
SYNTHETIC property, `display_name` (string, optional), on `Affineur` through
a per-tenant `extra_properties` entry. The EIE mirror (`eie_domains_root`) is a
copy of that spec, so both engines declare it in lockstep. No product code,
CEG file or shared fixture changed.

**Change** (only `tests/integration/test_observed_relationship_producer.py`):
- Each vocabulary carries `seed_fields`, one declared value per seeded label. The `it-observed-cave` vocabulary also carries `extra_properties`.
- `domains_root` appends `extra_properties` to the matching ontology node.
- A new `seed_node(tenant, id, role)` builds every seed row: identity plus `seed_fields`.
- The driver's seed op sends `{**fields, id_property: id}`.
- `seam` and `test_e2e_a_node_id_outside_the_declared_namespace_is_never_created` both use `seed_node`. The namespace test's raw-id row now carries `humidity_pct`, so EIE sends it and the `results == [False]` it asserts is CEG's namespace refusal. EIE's node sync performs no `refnamespace` check (`grep refnamespace app/engines/packet_router.py` finds only the relationship path, `:2889-2921`). The zero-node assertion is unchanged.

**Unit-level proof.** This is a throwaway test, not committed. It uses the module's own `domains_root`/`eie_domains_root` fixtures over the pinned CEG fixture domains, then `resolve_graph_sync_contract` and `project_graph_sync_row` exactly as `notify_graph_sync` does:

```
it-observed-cave AgingCave it.cave:71000001 identity_only= False defects= () dropped= ()
it-observed-cave AgingCave it.cave:71000002 identity_only= False defects= () dropped= ()
it-observed-cave Affineur it.affineur:81000009 identity_only= False defects= () dropped= ()
it-observed-cave AgingCave 71000077 identity_only= False defects= () dropped= ()
it-observed-orbit OrbitalDepot it.depot:72000001 identity_only= False defects= () dropped= ()
it-observed-orbit OrbitalDepot it.depot:72000002 identity_only= False defects= () dropped= ()
it-observed-orbit PropellantGrade it.grade:82000009 identity_only= False defects= () dropped= ()
it-observed-orbit OrbitalDepot 71000077 identity_only= False defects= () dropped= ()
2 passed
```

(The last row is an extra namespace-shaped probe on the second tenant; the committed namespace test seeds only the cave row.)

The second test in that file projects the pre-fix identity-only rows and
asserts they are still refused (`identity_only=True`), so the guard is
untouched.

**Not run here.** The full seam run needs Neo4j Enterprise and the Gate/CEG
peer images and virtualenvs, none of which are in this container. Docker is
present, but none of those images are. The deep-tier evidence is the next
nightly run.
