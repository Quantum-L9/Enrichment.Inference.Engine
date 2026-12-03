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

| Tenant | Label | Declared beyond the id at the pin |
|---|---|---|
| it-observed-cave | AgingCave | `humidity_pct` float, `washed_rind_programme` bool, `turnover_days` int |
| it-observed-cave | Affineur | **none** (only `affineur_id`) |
| it-observed-orbit | OrbitalDepot | `docking_ports` int, `reliability` float, and others |
| it-observed-orbit | PropellantGrade | `purity` float |

**Second guard: L5-GUARD-2 on an unproven tenant** (review finding, Codex P1 on
the first head `7c7e956`, verified in code). This module runs in the plain
"Run Integration Tests" step (`.github/workflows/ci.yml:700-719`), so it gets the
default seam configuration: CEG's two-writer flags are off. There, EIE's
pre-send probe `[{}]` is refused and the tenant stays unproven
(`probe_graph_sync_contract`, `packet_router.py:2059-2110`). A row carrying any
shared field is then deferred and `notify_graph_sync` returns `None`
(`packet_router.py:2585-2611`, `_shared_values_withheld` :971). On a legacy
endpoint, one that declares no provenance, every declared value field is shared
(`_shared_fields_of`, :951-967). So in this configuration a legacy-endpoint
node row has no sendable shape: an identity-only row is refused (EMPTY-CONVERGE)
and a row with any value is deferred (L5-GUARD-2). The first head's seeds
would have been deferred, not sent. Before #498, identity-only rows passed the
L5-GUARD-2 cut because they carried no shared field, which is why the fixture
used to work.

**Decision (lane-local).** Both guards stay as they are. The module builds its own tenant specs from
CEG's fixtures: it adds endpoints, ref namespaces, the observed mapping and
relevance, and drops childsync fields. Each seeded label's endpoint is now
declared in full mode for one *other* field, by adding that field's
`<field>_provenance` companion, `enum[enriched|observed]`. Under full mode only
provenance-declared fields are shared (`_shared_fields_of`, :963-965;
`full_mode`, `sync_field_set.py:152-163`). The seed value is a declared field
that is not governed, so the row is sent while the tenant is unproven. CEG
accepts such a companion when it is `enum[enriched|observed]` beside a storable
property (`engine/sync/row_contract.py:192-236` at CEG `1e2df88`).
`Affineur` and `PropellantGrade` each need one SYNTHETIC string property to
seed; `Affineur` also needs one to govern. The EIE mirror (`eie_domains_root`)
is a copy of the same spec, so both engines declare all of it in lockstep. No
product code, CEG file, workflow or shared fixture changed.

| Label | Governed (shared) by its companion | Seed value (declared, not governed) |
|---|---|---|
| AgingCave | `turnover_days` | `humidity_pct: 85.0` |
| Affineur | `specialty` (SYNTHETIC) | `display_name: "SYNTHETIC affineur"` (SYNTHETIC) |
| OrbitalDepot | `reliability` | `docking_ports: 4` |
| PropellantGrade | `purity` | `display_name: "SYNTHETIC grade"` (SYNTHETIC) |

**Change** (only `tests/integration/test_observed_relationship_producer.py`):
- Each vocabulary carries `seed_fields`, one declared value per seeded label, and `extra_properties`, the SYNTHETIC declarations including the provenance companions.
- `domains_root` appends `extra_properties` to the matching ontology node.
- A new `provenance_companion(name)` builds the companion declaration. A new `seed_node(tenant, id, role)` builds every seed row: identity plus `seed_fields`.
- The driver's seed op sends `{**fields, id_property: id}`.
- `seam` and `test_e2e_a_node_id_outside_the_declared_namespace_is_never_created` both use `seed_node`. The namespace test's raw-id row now carries `humidity_pct`, so EIE sends it and the `results == [False]` it asserts is CEG's namespace refusal. EIE's node sync performs no `refnamespace` check (`grep refnamespace app/engines/packet_router.py` finds only the relationship path, `:2889-2921`). The zero-node assertion is unchanged.

**Unit-level proof.** These are throwaway tests, not committed. They run the module's own `domains_root`/`eie_domains_root` fixtures over the pinned CEG fixture domains. They drive the real `PacketRouter.notify_graph_sync`, with the Gate client stubbed to answer as a flags-off CEG does: the probe is refused with `PROBE_FLAGS_OFF`, then the row gets a legacy ack (`ROW_LEGACY`). Both helpers come from `tests/unit/test_l5_guard.py`.

```
it-observed-cave AgingCave it.cave:71000001 shared= ['turnover_days'] batches= [[{}], [{'cave_id': 'it.cave:71000001', 'humidity_pct': 85.0}]] outcome= ACKNOWLEDGED
it-observed-cave AgingCave it.cave:71000002 shared= ['turnover_days'] batches= [[{}], [{'cave_id': 'it.cave:71000002', 'humidity_pct': 85.0}]] outcome= ACKNOWLEDGED
it-observed-cave Affineur it.affineur:81000009 shared= ['specialty'] batches= [[{}], [{'affineur_id': 'it.affineur:81000009', 'display_name': 'SYNTHETIC affineur'}]] outcome= ACKNOWLEDGED
it-observed-orbit OrbitalDepot it.depot:72000001 shared= ['reliability'] batches= [[{}], [{'depot_id': 'it.depot:72000001', 'docking_ports': 4}]] outcome= ACKNOWLEDGED
it-observed-orbit OrbitalDepot it.depot:72000002 shared= ['reliability'] batches= [[{}], [{'depot_id': 'it.depot:72000002', 'docking_ports': 4}]] outcome= ACKNOWLEDGED
it-observed-orbit PropellantGrade it.grade:82000009 shared= ['purity'] batches= [[{}], [{'grade_code': 'it.grade:82000009', 'display_name': 'SYNTHETIC grade'}]] outcome= ACKNOWLEDGED
it-observed-cave AgingCave 71000077 shared= ['turnover_days'] batches= [[{}], [{'cave_id': '71000077', 'humidity_pct': 85.0}]] outcome= ACKNOWLEDGED
4 passed
```

The same run proves both guards are untouched:
- The pre-fix identity-only rows still project `identity_only=True`.
- A row carrying the governed field `turnover_days` on the same endpoint is still deferred. Only the probe `[[{}]]` reaches Gate, and `graph_sync_shared_fields_withheld withheld=['turnover_days'] reason=contract_unproven` is logged.

**Not run here.** The full seam run needs Neo4j Enterprise and the Gate/CEG
peer checkouts with virtualenvs, none of which are in this container
(`EIE_REQUIRE_INTEGRATION=1` fails with "synthetic E2E needs sibling
Constellation.Gate (seam harness + .venv) and Cognitive.Engine.Graphs (.venv)
checkouts"). Validating CEG's spec model in-process also needed CEG's full
runtime dependencies, which were not installed. CEG acceptance of the
companions rests on reading `row_contract.py`, cited above. The deep-tier
evidence is the next nightly run.
