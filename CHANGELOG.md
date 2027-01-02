# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Fixed
- **A failed answer is counted as failed.** `enrich` and `converge` report a failure in `state`, which Gate and the
  Gate SDK do not read. So failures were missing from the metrics and traces, and Gate kept one as the answer to its
  key: the same request got the old failure back and never reached this service. Such an answer now also carries
  `status: "failed"`. Everything else in it is unchanged, and so is every other answer.
  - A `degraded` answer carries it only when it holds no value. One with values is a partial result and has none.
  - An `enrichbatch` answer carries it only when every entry in it failed.
  - Nothing is sent again by itself. A caller that repeats a failed request under the same key now starts a new
    attempt, which can cost a provider call. Before, it got the stored failure.
  - Contract: `docs/contracts/api/openapi.yaml` 2.6.0 (`EnrichResponse` and `BatchEnrichResponse`),
    `docs/contracts/converge/v1.md` rule 2, `docs/contracts/converge/response.v2.md` Revision 6.
- **`enrich` ends inside the time its caller waits.** The action ignored the packet's `timeout_ms`. A
  provider call could take 120 s and be sent up to three times, while Gate waits 25 s at most. Those calls
  were paid for and their answers reached nobody. `enrich`, `enrich-and-sync` and `discover` now end
  within `timeout_ms`, and never take more than 25 s.
  - One provider call may use all the time that is left, except 2 s that are kept for the answer. So a
    reply after 21.5 s is still an answer.
  - A retry, a fallback or a further variation starts only when 5 s are left for it. A further variation
    also needs at least the time the first reply took.
  - **A request with a limit of 3 s or less gets no provider call:** 2 s are kept for the answer, and a
    call needs 1 s.
  - A run stopped for time answers `failed`, and its `failure_reason` starts with
    `request_deadline_exhausted`. A usable reply that did arrive is kept: the answer is `completed`, and
    `feature_vector.deadline_cut_calls` says how many calls are missing from it.
  - Saving a completed result and its graph write no longer hold the answer past the limit. They go on
    after it, and a failure is logged. A stopping service waits 5 s for them.
  - `enrichbatch` and the HTTP routes, `POST /api/v1/discover` included, are unchanged: their calls can
    still outlast the caller.
  - Contract: `docs/contracts/api/openapi.yaml` 2.6.1, descriptions only.
- **`converge` no longer drops a reply that arrives in time.** One provider call was cut at 20 s, although the
  limit is 25 s. This has been so since 3.0.0. The rest went to a second call of 2 or 3 s that could not
  finish and may be billed. `converge` now follows the same rule as `enrich`.
  - One call may use all the time that is left, except 2 s that are kept for the answer.
  - A retry, a fallback, a further variation or a further pass starts only when 5 s are left for it.
  - When no pass got an answer and time ended the last one, the answer is `degraded` with
    `deadline_exhausted`. With one variation it used to be `failed` with `all_passes_failed`.
  - A run completes on the requested values it found, also when time cut the next pass or kept it from
    starting. `feature_vector.passes_cut_by_deadline` then names those passes, and `convergence_reason` is
    `deadline_exhausted` when the next pass did not start. Before, a run whose next pass could not start was
    `degraded`: it was not saved, and a response v2 held no value. A run that found nothing still is.
    `docs/contracts/converge/v1.md` rule 2 and `response.v2.md` Revision 7 say so.
  - The answer leaves 0.5 s before the limit, so the caller gets it and not its own timeout. The store that
    keeps a finished answer for a repeated request no longer holds it past that point. An answer it could not
    keep in time is saved and returned all the same, but a repeat of the request is then researched, and paid
    for, again.
  - Contract: `docs/contracts/api/openapi.yaml` 2.6.2, descriptions only.
- **What the 5 s rule costs.** It applies to `enrich`, `discover` and `converge`. 5 s is a judgement, no run times
  were measured for it.
  - A first call that fails after about 17 s gets no second attempt.
  - With a limit below about 8 s, one early failure ends the run.
  - When the first reply of a pass takes about 11.5 s or more, no second one is asked. Two replies that would
    have contradicted each other are then not compared, and the confidence does not show it. Only
    `deadline_cut_calls`, or `passes_cut_by_deadline`, does.
  - In `converge`, no second pass is made when the first one took about 18 s or more. Fields it did not find
    stay missing.

### Before cartridge 0.6.6 is served
Revision 0.6.6 of the PlasticOS cartridge is in this repository and is not served. Serving it means pointing
`domains/plasticos/current.json` and `domains/plasticos/spec.yaml` at it, in a release of its own.

**No EIE release that serves cartridge 0.6.6 goes to production before every production consumer that pins a cartridge version accepts 0.6.6.**

**Before the EIE and CEG pair with cartridge 0.6.6 is released, an explicitly identified authorized human has reviewed both candidates as exact bytes, as `docs/runbooks/native-domain-pair-release.md` requires.** The receipt of 0.6.6 names an AI session and does not meet that.

In this order:
1. Deliver the graph writes still queued in `graph_sync_intents`, held ones included, while cartridge 0.6.5
   is served. A write recorded under 0.6.5 ends `refused:contract_changed` once 0.6.6 is served.
2. At the moment the release goes live, the production consumer changes its two matching settings. EIE serves
   one version, so a pin on 0.6.5 gets `cartridge_pin_mismatch` from then on.

What 0.6.6 changes against 0.6.5:
- A line of `processed_polymers` also states what it accepts: `mfi_min`, `mfi_max`, `density_min` and
  `density_max`, as CEG's pack does since 1.9.0. The pair check of 0.6.5 with CEG's packs 1.10.0 and
  1.11.1 names these four properties and nothing else. Production runs 0.6.5 beside 1.10.0 today.
- `tier` is `managed_by: computed`: converge and the sweep ask no provider for it, and drop one a reply
  volunteers. **Whether only the rule may set the tier is still to be decided.** `material_grade` is not
  computed: the rules grade HDPE only, and a source may state a grade.
- The `enrich` action does not read the cartridge. A request that names `tier` there still gets the
  provider's answer; it writes no graph row.
- CEG's `approved_research_fields` is written by the CRM. EIE does not declare it, so it can be neither
  requested nor sent.

## [3.3.0] - 2027-01-01 — Steadier research answers, and a smaller production image

Production keeps the PlasticOS cartridge it serves today, 0.6.5. Requests and their answers keep their form.

### Before deploying this release
- Nothing to set. There is no new database migration since 3.1.1, so 3.2.0 runs on the same database if this
  release is taken back.

### Changed
- **The PlasticOS cartridge stays 0.6.5.** 0.6.6 was merged after 3.2.0 and is not served; the conditions for
  it stand under Unreleased. A consumer that pins 0.6.5 needs no change.
- **The served cartridge lacks four limits that CEG's pack states for a line:** `mfi_min`, `mfi_max`, `density_min` and
  `density_max`. A caller sees no change from 3.2.0: research neither asks for these limits nor returns them, and EIE sends
  no research result to the graph.
- **Converge can stop when only computed fields are missing. No flag.** Once every field a provider can
  answer is ready, a field that no rule derived costs no further provider call. The `convergence_reason` is
  `only_computed_fields_missing`. Cartridge 0.6.5 declares no computed field, so PlasticOS sees no difference
  yet.
- **The public image tags name the production variant.** `docker-build.yml` builds `Dockerfile.prod`. Until
  now `latest`, `3.2` and `3.2.0` were the development image, whose entrypoint migrates the database, and the
  vulnerability scan described that image. l9-deploy was not affected: it runs the release's own digest (#668).
- The images use the `python:3.12-slim` of 2026-12-19, and the production image no longer carries `curl`; its
  health check uses Python. High findings of the scanner go from 83 to 53 for the production image, none of
  them with a fix in Debian on 2026-12-30 (#668).
- `L9_OBSERVATION_PREMISES_TENANTS` limits observation premises to the tenants it names (#665). The deployment
  contract now states both settings: the premises stay off, and the list names `l9-ops` only (#675).
- Gate_SDK 1.3.4 to 1.4.1 (#651, #671), FastAPI 0.168.0 to 0.168.4, httpx 0.28.1 to 0.29.0, OpenTelemetry
  1.46.1 to 1.46.2 and smaller updates (#658).

### Fixed
- **Replies that differ in an optional number of a list element no longer lose the element. No flag.**
  - Replies agree on a list element without its optional numbers; each number is then voted on by
    itself. One without enough agreement is left out and named in the new, optional
    `field_evidence[*].disputed_properties`, because a missing bound reads as "no limit".
  - An optional number that cannot be read ("0.3 g/10min", NaN, true) costs that number, not the
    whole list. This holds for a provider's line and for the caller's own.
  - What an element is (its text and its required properties) must still be agreed on.
  - Contract: `docs/contracts/converge/response.v2.md` Revision 5 (section 14). The lines of cartridge 0.6.5
    have no such number, so PlasticOS sees no difference yet.
- `docker-compose.prod.yml` checked `/health`, which the API answers with 404, so its container never became
  healthy. It checks `/api/v1/health` (#668).

### Test material and tools for the L9 domain
No running service loads any of it, and nothing of it is published or enabled (#647, #649, #666, #667, #671,
#673, #674, #675).
- The `l9-ops` fixture cartridge 0.4.0, with its census and the path from EIE to CEG tested against CEG's
  proposed pack 0.11.0. Record: `docs/campaigns/l9-domain-operationalization-01-12-26-26/`.
- The request tool ranks missing evidence by the credit the engine computes for the one field that blocks it.

## [3.2.0] - 2026-12-26 — Telemetry reaches C2, and staging has its own target

### Before deploying this release
- **Three addresses moved from the deployment contract to the secret store, for production too
  (#635).** The target's Infisical environment must hold `REDIS_URL`, `GATE_URL` and
  `GATE_INTERNAL_URL`; their values are in `readme/CICD_PIPELINE.md`. A release without one of them, or
  with one that names another environment's host, is refused by its service probes and rolled back.
- There is no new database migration since 3.1.1.

### Added
- **Staging on C2 (#635).** `targets.staging` deploys beside production with its own container,
  PostgreSQL, Redis, volumes, secret store environment and backup folder. **L9 Release** offers
  `staging`; both targets need a `v<MAJOR.MINOR.PATCH>` tag.
- **A fixture cartridge and a request tool for the L9 operational domain (#645, #646).** They are test
  material and a tool. No running service loads them.

### Security
- **Published domain files are readable by their owner only (#639).** The store wrote them readable by
  their group; publisher and reader are one user.

### Fixed
- **A release rendered by today's l9-deploy keeps its telemetry.** l9-deploy (ADR 0030) names the
  collector's HTTP port and `OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`. EIE sent gRPC to whatever
  address it was given, so its next release would have lost every trace and metric with the collector
  running. EIE now sends OTLP over HTTP when the deployment asks for it, and gRPC as before otherwise.
- **Telemetry names the running release.** The service name, version, environment and commit that
  l9-deploy declares win over EIE's own defaults; the version was recorded as `unknown`.
- The deployment contract turns FastAPI's own exporter off, so nothing is sent twice.

## [3.1.1] - 2026-12-24 — Production on the rebuilt C2

Patch release, and the first that can deploy to the rebuilt C2. It also carries every fix
merged since 3.1.0, which was tagged but never deployed.

### Changed
- **The deployment brings its own databases.** C2 was rebuilt on 2026-12-24 with an empty disk
  and a new SSH host key. The contract pins that key and declares PostgreSQL 16 and Redis 7
  under `targets.production.host.prerequisites`; l9-deploy creates them, with the `enrich` role
  and database (l9-deploy ADR 0014, 0022, 0024).
- **`DATABASE_URL` names a new host.** The containers are now
  `enrichment-inference-engine-postgres` and `enrichment-inference-engine-redis`, because
  l9-deploy accepts only names that carry the project id. In Infisical, `DATABASE_URL` is
  `postgresql+asyncpg://enrich:<password>@enrichment-inference-engine-postgres:5432/enrich`.
  A deploy with the old host stops before the image is pulled.
- `docker: managed`, as l9-deploy ADR 0013 requires on C2.
- **A published cartridge revision is parsed and validated once per identity,
  not on every load (2026-12-22, work package CIC01-C1). No flag.**
  - Every load still reads the pointer, the receipt and the spec bytes, hashes
    them, binds the digest to the pointer, validates the receipt and re-reads
    pointer and receipt before returning. Only the YAML parse and the
    native-shape validation of an unchanged identity (revision SHA-256,
    receipt digest, pointer digest) are reused, from the reader's existing
    bounded cache.
  - Measured on the PlasticOS cartridge 0.6.5: a warm load 24.4 ms to 0.68 ms;
    the three loads of one converge v2 request 71.6 ms to 2.2 ms. A first load
    is unchanged.
  - Contract: `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` (*Native validation*).

### Fixed
- **A node row whose id is outside its endpoint's ref namespace is no longer
  sent or retried (2026-12-22, work package CIC01-A5). No flag.**
  - CEG refuses such an id every time (pack 1.7.0) and answers a generic
    `ValidationError` failure packet. Before this fix the row was sent up to
    eight times, with 2 s to 300 s backoff, before ending `failed_terminal`.
  - `notify_graph_sync` now applies CEG's rule to the row it is about to send:
    a string of at most 256 characters that starts with `<refnamespace>:`,
    with a non-empty remainder and no whitespace. A row whose id is not one is
    never sent. The outcome is refused, reason `id_outside_ref_namespace`,
    logged as `graph_sync_refused_id_namespace`.
  - An endpoint that declares no `refnamespace` is unconstrained. PlasticOS
    declares `res.partner` on `/v1/sync/facilities`, so a Facility id must be
    `res.partner:<record id>`.
  - Unchanged: the two-writer guard. An unproven tenant is still probed, and
    an intent that would lose a shared field is still deferred, whatever its
    id. How a worker failure packet is classified is also unchanged.
  - Contract: `docs/contracts/data/graph_sync_intents.md` (*Ref namespace*)
    and `docs/contracts/dependencies/constellation-gate.yaml` (`sync.refusal`).

- **Converge admits only what it can stand behind.** A reply that describes another company is
  refused (#628). Values are asked for in units and only confident answers are admitted (#632).
  Providers are shown identity facts only (#631). A derivation states evidence for every input
  it names (#633).
- A repeated, completed converge request is answered from the store instead of being researched
  again (#630).
- Readiness checks the database, and EIE's own limits no longer block work it accepted (#625).
- A graph write that Gate refuses for a missing permission is held, and carries its correlation
  id (#626).

## [3.1.0] - 2026-12-21 — PlasticOS relationship endpoint

Minor release: cartridges gain an additive relationship grammar. `v3.0.1` was
tagged, but its release run stopped at the SDK release gate on five findings in
tests; this release clears them. The application, node, response and inference
versions move to 3.1.0. The OpenAPI contract keeps its own version.

Peers: CEG v2.5.2 with design pack 1.7.0, PlasticOS cartridge 0.6.5, Gate main
11a482b3, `constellation-node-sdk` 1.3.4 (`v1` @ 5c1cfc20). Do not use CEG v2.5.1
for the closed loop: with its PacketStore on, it loses every Gate-routed match
(fixed by CEG #844).

EIE's own cross-repository tests run CEG 596284db, which carries the same pack,
and Gate 1b599afb.

Nothing is activated: every feature flag keeps its default, no cartridge is
published to an environment, and nothing is deployed.

### Added
- **A native cartridge may declare a relationship sync endpoint and `refnamespace`
  (2026-12-21, Lane D, BLOCKERS D-7 and W3-M). No flag changes.**
  - The validator admits the grammar the observed-association resolver already
    reads, and refuses a malformed mapping. Cartridge schema 1.1.0.
  - `eie-ceg-sync/v2` compares a relationship endpoint, and a node endpoint's
    `refnamespace`, for exact equality with CEG's.
  - PlasticOS cartridge 0.6.5 mirrors CEG's pack 1.7.0. A caller that pins the
    0.6.4 cartridge gets `cartridge_pin_mismatch` until it moves its pin.

## [3.0.1] - 2026-12-21 — Post-convergence maintenance release

Patch release of the current merged main line after v3.0.0. This release aligns
the application, node, response, and inference version authorities at 3.0.1; it
contains no new feature, provider, or activation change.


### Added
- **Enrichment sweep revision 1: optional candidate member `focus_fields`
  (2026-12-20, closed-loop campaign WP2.4, ADR-014), behind
  `L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED` (default off: unchanged).**
  - A candidate may name the fields it wants researched. They only narrow the
    targets CEG's readiness named and the cartridge declares; a focus name
    outside them is never enriched.
  - A candidate whose targets share no name with its focus is skipped
    `no_focus_targets`; the dropped targets are counted in
    `stats.targets_dropped_unfocused`. Both appear only for a sweep that used
    `focus_fields`.
  - With the setting off the member is unknown and its candidate is rejected
    `invalid_candidate`, as before. A request without `focus_fields` produces
    the same targets, results and stored rows as before.
  - Contract: `docs/contracts/enrichment-sweep.md` section 8, pinned by
    `tests/contracts/tier2/test_enrichment_sweep_focus_fields_contract.py`.

## [3.0.0] - 2026-12-09 — First tagged release

First tagged release of the Enrichment Inference Engine (`v3.0.0`), cut from main
at the close of the EIE-CEG-CONV campaign under a feature freeze. The application
version moves from 2.3.0 to 3.0.0 by operator decision (2026-12-09: EIE releases
as 3.0.0, CEG as 2.5.0); 2.3.0 and the dated sections below were never tagged or
published. The OpenAPI contract keeps its own version, 2.5.0. Compatible peers:
CEG v2.5.0, Gate_SDK `constellation-node-sdk` 1.3.4 (`v1` @ 5c1cfc20), Gate
1b599afb. Every feature flag keeps its default; nothing here deploys or
activates a tenant. `infra/k8s/**` keeps 2.3.0 (K8S-DEFER).

The entries below, up to the next dated heading, are what this release contains.

### Added
- **Relationship-evidence withdrawal contract v1 changes (2026-12-05, N21 contract v1
  acceptance D-2, D-3, D-4), behind `L9_RELATIONSHIP_WITHDRAWAL_ENABLED` (default off:
  byte-identical).**
  - D-2: `withdrawal_not_owner` is a recognised refusal of a versioned assert row and
    answers `refused/WITHDRAWAL_NOT_OWNER`, not the count-based fallback.
  - D-3: an assert without `evidence_version` of evidence the ledger holds a version for is
    refused locally as `EVIDENCE_VERSION_REQUIRED`; nothing unversioned is sent for it.
  - D-4: migration 009 keys `relationship_evidence_ledger` on
    `(tenant_id, relation_type, evidence_ref)`, CEG's evidence identity.
- **Relationship-evidence withdrawal v1 (2026-12-04, lane N21, N21 contract v1
  acceptance; joint with CEG M2-L9), behind `L9_RELATIONSHIP_WITHDRAWAL_ENABLED`
  (default off: byte-identical).**
  - The observed-association ingest accepts `op` (`assert`/`withdraw`),
    `evidence_version` (int >= 0, set by the source owner and carried
    unchanged) and `reason` (one of five).
  - An acknowledged assert is recorded in the new `relationship_evidence_ledger`
    (migration 008).
  - A withdrawal is sent only for evidence that ledger shows this tenant,
    provider and attested source carried, at a version strictly above the
    recorded one; anything else is refused locally.
  - It travels on the same `notify_relationship_sync` route as the v1 row
    `{relationship_type, evidence_ref, from_id, to_id, evidence_version,
    op: "withdraw", reason}`. Flag-on assert rows carry `op: "assert"`.
    CEG's per-row outcome (`relationship_rows`) is recorded; only `withdrawn`,
    and `reinstated` for a re-assert, succeed.
  - Wire names live in `app/engines/relationship_withdrawal_wire.py`, pinned to
    CEG M2-L9 (Cognitive.Engine.Graphs PR #666, head `054b37f`).

  Contract: `docs/contracts/observed-association-ingest.md` §7.
- **Declared line shaping: `items.sourcemap` on a childsync list<map> field
  (2026-12-04, lane N15 (a), operator decision D14).** A cartridge declares how
  a source record list becomes wire lines:
  - `detect` keys;
  - per line key, `from` dotted paths with a closed converter set
    (`trimmed`, `text`, `decimal_id`) and `optional`;
  - `on_empty: omit|keep`.

  `app/engines/sourcemap.py` evaluates it with no domain vocabulary. Native
  spec validation refuses a malformed or misplaced sourcemap, and requires the
  childsync `targetid` and `edgeidentity` keys to be mapped and required. The
  key is EIE-only: the `eie-ceg-sync/v2` verdict does not change. The converge
  graph leg uses a declared sourcemap and otherwise falls back to
  `polymer_capability`, so no cartridge changes behaviour in this release. A
  parity oracle proves the PlasticOS declaration that N15 (b) will publish is
  byte-identical to that module.
- **An echoed request line list is never sent as EIE's `enriched` lines
  (2026-12-02, lane L5-C-F1, decision L5-C-F1-PREREQ).** On a two-writer row
  (it declares `line_provenance`), `converge_graph_fields` drops each line of a
  line field with a childsync `edgeidentity` (`processed_polymers` / `line_id`
  on PlasticOS 0.6.3) that equals, identity and value, a line the request
  entity itself carried: Odoo's `observed` contribution echoed by the
  provider. Only lines EIE derived otherwise are sent, labelled `enriched`; a
  line with an echoed `line_id` but another value is EIE's own claim and is
  sent; when every line is an echo the field is omitted, never `[]`. The
  converge answer is unchanged; domains without a two-writer line field, and
  synthneutral, are unchanged. The PlasticOS witness now asserts no echoed line
  is sent. Contract: `docs/contracts/data/graph_sync_intents.md` *Field set and
  provenance*.
- **The `enrich` action writes no graph row to a two-writer endpoint
  (2026-12-02, ENRICH-GRAPH-SKIP in #455, master ruling option B).** When the
  tenant's resolved graph-sync contract declares `line_provenance` (PlasticOS
  0.6.3 Facility), `handlers._persist_and_sync` does not ask for the unlabelled
  graph leg of `enrich` / `enrich-and-sync`: no durable intent, nothing sent
  (CEG would refuse the row `line_provenance_absent`, terminal). The result is
  persisted exactly as before and the answer and stored result are unchanged:
  until 3.0.0 the skip is visible in logs and metrics only. Log
  `graph_write_requires_converge`, OTLP counter `eie_graph_write_skipped_total`
  {`tenant`, `reason`}. Without `line_provenance`, or with an unresolved
  contract, the leg runs as before; `converge` is untouched.
  No migration: production never ran two-writer.
  Contract: `docs/contracts/data/graph_sync_intents.md` *Enrich graph leg on a
  two-writer endpoint*.
- **No shared field reaches a CEG whose two-writer contract is not live
  (2026-12-01, lane L5-GUARD, M16, addendum A1.1).** Per tenant, EIE treats
  CEG's two-writer contract as live only after a sync answer that is a
  well-formed `l9.ceg.sync-ack/v1` block refusing no row
  `writer_node_unmapped`; any other answer, and a restart, makes the tenant
  unproven at once. An unproven tenant is probed with one batch `[{}]` (no id,
  no field; CEG writes nothing) before a row is sent. Until it is live,
  `project_graph_sync_row` cuts the shared fields (`packet_router.shared_fields`,
  derived from the domain spec: the provenance-declared fields, or every value
  field of a legacy endpoint such as PlasticOS 0.6.2) and the durable intent is
  settled `deferred` (`contract_unproven`) with its full field set, spending no
  attempt; a request that may still land (an earlier timed-out claim, or a
  transport retry inside the deferred claim) keeps holding newer versions of
  its subject for the max-apply window, also when the bound drops it. A
  failure packet whose `error` is exactly
  `TwoWriterContractNotLiveError` defers instead of retrying (the one GAR A5
  carve-out); every other failure packet keeps the bounded retry. Deferred
  intents are bounded per tenant by count and age
  (`L9_GRAPH_SYNC_DEFERRED_MAX_COUNT`, `L9_GRAPH_SYNC_DEFERRED_MAX_AGE_DAYS`); at the
  bound the oldest is dropped with a log line and a counter. A deferred version
  holds every newer version of its subject on every claim path (decision
  L5-GUARD-C): none is sent, not even with its shared fields withheld, until
  the deferred one is released (replayed first, so nothing is superseded) or
  dropped at the bound; held versions are counted as `held_behind_deferred` on
  `graph_intent_deferred_count`. An unproven tenant
  holding deferred intents is re-probed at process start and then on the
  recovery cycle with the retry backoff (2 s doubling to 300 s, restarted by a
  demotion); once it is live every deferred intent is released and replayed in
  its original order. A promoting answer applies only when the demotion epoch
  its request recorded at send time is still current, so a late answer never
  restores live after a refusal. No flag and no kill switch. **Behaviour change:** an
  EIE deployed against a CEG whose two-writer flags are off writes no shared
  field for that tenant until CEG's flags and writer map are set.
  `graph_sync_intents.md` gains a *Two-writer guard* subsection.
- **Admitted undeclared enriched values reach CEG as A2 extension keys
  (2026-12-01, lane L10-b).** With the run's graph-only toggle ON,
  `handlers.converge_graph_fields` adds each admitted, non-null scalar value
  of a name the endpoint does not declare to the graph field set, labelled
  `X_provenance: enriched` (with the labeller's `X_confidence`, L10-c rule).
  `project_graph_sync_row` sends it flat on the row, without the mark, only
  once CEG has answered with a well-formed `ack_extensions`
  (`l9.ceg.sync-ack/v1.1`) for the tenant, and only on an enriched row; CEG
  captures it as `xenr_<name>` (addendum A2 (a)). A2's bounds are applied
  before sending (scalar, at most 4 KiB, lower snake case name, at most 32
  undeclared keys per row in name order); anything outside is logged and not
  sent. Until CEG reports a key captured it stays pending in the durable
  intent, and the next sync of the subject carries it
  (`pg_store.pending_extension_values`). `graph_sync_intents.md` gains an
  *Extension keys* subsection.
  As built, with three limits that lane L10-b2 removes: extension keys go on
  rows only, never on line items; undeclared values the request schema drops
  in `_run_canonical_converge` are not sent; and when the extension history
  cannot be read, no extension key is sent, the declared values still go, and
  that run's extension values are not kept.
  The labeller is the only source of every EIE companion (`X_provenance`,
  `X_confidence`, `line_provenance`) on every path into a sync payload: an
  input value of such a name beside a present or declared X is dropped, on
  converge v1 and v2 from the admitted and consumer-observed values, and on
  the `enrich` action from the provider's raw `fields`, so an `enrich` row no
  longer carries the provider's provenance or confidence. None forges the
  extension mark (audits of #454 at `e24a5e3` and `8e260b8`, PR #464). The
  labeller attests the names it marked (`eie:extension_keys`, never sent), and
  the router and the extension history read a mark only for an attested name,
  so a stored intent no labeller wrote, replayed by the recovery loop or
  written before this lane, yields no extension key (re-audit at `0c8471f`).
- **A2 extension keys from line items, cut values and an unreadable history
  (2026-12-02, lane L10-b2, M-L10-GO D10-1, M-A2, M-L10B-SCOPE).** With the
  run's graph-only toggle ON: an admitted undeclared scalar on a keyed line item
  of an enriched row travels flat on that item once CEG support is seen
  (attested as `eie:line_extension_keys`; A2 bounds per item, an offending key
  dropped and logged, never the item; pending per item by edge identity until
  CEG reports it captured, a guard-suppressed line restored meanwhile, no
  nested confidence trusted; only keys within A2's bounds attested or held,
  and a pending item value never rejoins under a key the item now declares;
  a key CEG captured unchanged is not sent again (`eie:line_extension_settled`)
  and frees its share of the 32-key bound, until an applied list removes its
  edge); an admitted undeclared scalar the
  request schema cut is captured before the cut, on v1 and v2, and becomes an
  extension candidate while the answer is cut exactly as before; and when the
  extension history cannot be read the run still sends no extension key but
  holds its extension values in the intent's own field set
  (`eie:extension_held`), read back as pending, so the next readable sync
  sends them. The three *As built* limits of L10-b are removed.
- **Joint retraction v1, EIE half (2026-12-04, lane N17, decision D15 v1),
  behind `L9_GRAPH_RETRACTION_ENABLED` (default off; off is byte-identical).**
  - A `graph-inference-result` output with `op: retract` is recorded once in
    `graph_retractions`, and the targets holding its finding become
    `rejected(retracted)`.
  - Each converge value EIE derived purely from that finding (lineage stored
    per intent in `graph_sync_intents.field_lineage`) is withdrawn on the node
    sync row as `withdrawn_fields`, with a strictly greater `sync_version`.
  - The ack's `withdrawals` block and `not_applicable` entries are parsed and
    recorded.
  - Migration 007 is additive and reversible.
  - Contracts: `graph_return_intake.md` *Retractions*, `graph_sync_intents.md`
    *Withdrawal*.
- **Joint conflict carrier v1, EIE half (2026-12-04, lane N20, decision D16 A),
  behind `L9_GRAPH_CONFLICT_MARKER_ENABLED` (default off; off is byte-identical).**
  - Beside a provenance-governed field a converge sends with no value, the node
    sync row of a `line_provenance` endpoint carries `F_state` (`conflicting`
    or `unknown`; absent means known), read from the converge's `field_evidence`.
  - For a field the cartridge declares non-PII, `F_conflict` carries 2-8 scalar
    candidates with source and confidence; otherwise the state travels alone.
  - The echo guard settles markers like companions, an extension key may not
    end in `_state` or `_conflict`, and L5-GUARD withholds a shared field's
    markers with it.

### Fixed
- **An empty converge writes nothing to the graph (2026-12-02, lane
  EMPTY-CONVERGE, master ruling X-CEG-ROWREFUSE again).** A converge whose
  final field set carries no value, for example when the echo guard
  suppressed every value, no longer records an intent. It is logged as
  `converge_graph_write_skipped` and counted in `eie_graph_write_skipped_total`
  with reason `no_fields_to_write`. The router also refuses any row that
  carries nothing but the identity, before the probe and before Gate. That
  refusal is reason `identity_only_row`, logged as
  `graph_sync_refused_identity_only_row`. Before this fix, such a row was sent
  as `{<id property>}`: on Community it created a stub node, and on Enterprise
  it failed the required-property constraints and retried to
  `failed_terminal`. Contract: `docs/contracts/data/graph_sync_intents.md`
  *Empty field set*.
- **The stale-sweep poll never outlives a rewiring to an injected store
  (SWEEP-ISO, 2026-12-02).** `sweep_handlers.init_sweep(store=...)` left a
  poll that an earlier production wiring had started in place. While it ran,
  it closed sweeps in the caller's store, and once finished it made
  `test_production_wiring_starts_the_poll_and_an_injected_store_does_not` fail
  depending on test order. Injected-store wiring now detaches the poll and
  cancels it, and `stop_stale_sweep_poll` awaits a detached poll until it has
  unwound. Contract: `docs/contracts/enrichment-sweep.md` section 3, pinned by
  `tests/contracts/tier2/test_enrichment_sweep_interrupted_contract.py`.
- **v2 `X_confidence` is the consensus field score, as on v1 (L10-c3,
  M-XCONF, 2026-12-01).** The v2 graph leg labelled companions from the
  admitted `field_evidence` confidence: the confidence tracker's normalised
  value, the pass's overall confidence for a field the pass held no score
  for, and present for inferred values. It now takes the source v1 takes
  (L10-c2): the consensus field score (`feature_vector.per_field_confidence`)
  of the pass that produced the admitted value, as the pass carried it, with
  no fallback; inferred and graph-seeded values send no companion; the
  labeller still omits and logs an invalid value. The v2 answer (`fields`,
  `field_evidence`, overall `confidence`) is unchanged.
- **The echo guard resyncs a confidence companion (L10-c4, M-XCONF-2,
  M-L10C4-C, 2026-12-02).** An unscored repeat of a scored value was suppressed
  on value and provenance alone, so CEG's M-XCONF-2 cleanup never ran and the
  graph kept a stale `X_confidence`; a score restored after a cleanup was
  suppressed against a settled confidence the graph no longer held. Each
  guarded field set now records its enriched scalars' companion state
  (`eie:companion_state`, written by `handlers.converge_graph_fields` right
  after the guard; `project_graph_sync_row` skips it, so it is never on the
  wire nor logged as an undeclared field dropped), an acknowledged intent
  settles it, and the guard suppresses an enriched field only when the companion state
  matches too. History from before this change, an unreadable history and an
  unacknowledged write resend. Unflagged (a correctness fix of the guard).
- **Code-scanning alerts in `app/` (SCAN-72, 2026-12-01).** Sixteen alerts
  from Core's nightly scan (issue #379), each classified with evidence.
  - Path injection (#923–#926): a domain name cannot be `..`, contain `/` or
    be absolute (the tenant-id grammar refuses it), but the legacy loader
    followed a symlink out of the domain root. Every path built from a domain
    name is now resolved and refused when it leaves the root, judged on
    path components (`a..b` still loads). An in-root symlinked legacy spec
    keeps its tenant directory as the base of a relative
    `inference_rules_path`, as before.
  - File modes (#1768): the publication store created directories `0o755`
    and files `0o444`, open to other users, against its own `0o550`
    no-access-for-others contract. Directories are now `0o750`, files
    `0o440`. #1260 matched the `0o550` revision mode itself, now a named
    constant.
  - Broad excepts (#1259, #1261, #1262, #1266, #1268, #1269): the Redis
    loop-state fallback and the Anthropic and OpenAI availability probes
    swallowed failures silently; each now logs its cause. The other three
    already re-raised or logged and keep their behaviour.
  - Bandit: the converge v2 type guard is an explicit refusal instead of an
    `assert` (#1729). The `"pass"` gate verdict (#1730) and the seeded
    simulation PRNG (#1731, #1732) are not security-relevant; evidence is in
    the PR.
- **The enrichment sweep reads the assessed id where CEG puts it
  (2026-12-01).** `enrichment_sweep.parse_assessment` read each
  `health_batch_assess` reply entry's id from a top-level `entity_id`. CEG's
  `EntityHealthResponse` has no such key; the id is only
  `entity_health.entity_id`. So every candidate ended `readiness_absent`, and
  the sweep never selected an entity (found by Gate's live seam rail, test b2).
  The id is now read from `entity_health.entity_id` only, with no top-level
  fallback. The unit-test double, which had invented the top-level key, now
  builds CEG's shape. `docs/contracts/enrichment-sweep.md` §3.4 names the key.
  Deliberate outcome change: an entry with no matchable
  `entity_health.entity_id` used to be matched by its top-level id and got
  whatever its `entity_health` yielded (a readiness, or `readiness_malformed`).
  It is now unmatched, so its candidate ends `readiness_absent` unless another
  entry names it. CEG never sends a top-level id. An entry that names a requested id with
  malformed readiness fields stays `readiness_malformed`.
- **An unproven tenant's row that would lose a shared field defers the whole
  intent (L5-GUARD-2, X-CEG-ROWREFUSE option 1, 2026-12-02).** L5-GUARD sent
  the cut row (identity-only on legacy PlasticOS) while a tenant was unproven.
  CEG makes every spec-required property an existence constraint on Neo4j
  Enterprise, so for a subject CEG had not seen (`Facility.name` is required
  and shared) the write failed with `ExecutionError`, the bounded retry ended
  `failed_terminal`, and the whole intent was lost. Now nothing but the probe
  is sent: the whole intent is deferred (`contract_unproven`) and replays in
  order once live, under the L5-GUARD-C hold and the deferral bounds.
  **Operational consequence:** between EIE's deploy and CEG's two-writer flags
  and writer map being set, no new EIE value reaches the graph for a guarded
  tenant from any intent that carries a shared field (on PlasticOS every
  Facility value field is shared); the owner controls that window (order-A
  runbook).

### Changed
- **Deploy profile turns Gate self-registration off (2026-12-02, INFRA-D1,
  DG4a).** `.l9/deployment.yaml` sets `GATE_REGISTRATION_ENABLED: "false"`:
  Gate holds a static registry and refuses `/v1/admin/register` in
  staging/prod. The profile's `environment` block is environment-invariant,
  so every target released from it, dev included, stops registering. Gate's
  static registry entry for `enrichment-engine` (converge, enrich) must be
  deployed before a release starts from this profile. File change only; no
  deploy.
- **Release builds `Dockerfile.prod` (2026-12-02, DEPLOY-PROFILE).**
  `.github/workflows/l9-release.yml` publishes the production image
  (`Dockerfile.prod`: non-root, no migration in its entrypoint) instead of the
  dev `Dockerfile`. The deploy profile comment now names every
  Infisical-sourced signing value, and `AGENTS.md` §Forbidden Commands records
  that the l9-deploy pre_start migration after a verified backup is the
  sanctioned production schema step.
- **Enriched values carry `X_confidence` (2026-12-01, L10-c).** Under CEG
  addendum A2 (b), `handlers.converge_graph_fields` passes each admitted
  field's `field_evidence` confidence to `sync_field_set.label`, which adds
  `X_confidence` (a finite float in [0.0, 1.0]) beside each scalar value
  labelled `enriched`. The labeller is its only source: an incoming
  `X_confidence` is replaced or dropped. None is sent without evidence (never
  fabricated), for an observed or legacy value, or for a childsync container;
  an invalid confidence is omitted and logged
  (`sync_confidence_companion_omitted`), never clamped, and the row is still
  sent. `project_graph_sync_row` keeps a companion, declared or not, only
  beside a scalar labelled `enriched`; the echo guard resends a field whose
  confidence the graph does not hold. Contract:
  `docs/contracts/data/graph_sync_intents.md` *Confidence companions*.
- **`L9_GATE_SIGNING_KEY_IDS` comment states the real behaviour (2026-12-01).**
  The settings comment in `app/core/config.py` said an unset binding in
  staging/prod is "logged at error level". It now matches
  `resolve_gate_key_binding` / `gate_ingress_violation` in
  `app/middleware/gate_ingress.py`: unset in staging/prod refuses startup
  before the node accepts connections; unset elsewhere runs the Gate claim
  checks only and logs a warning. All of this applies only while Gate-only
  ingress is enforced (`L9_ENFORCE_GATE_ONLY_INGRESS`, required in
  staging/prod; when it is switched off elsewhere, `install_gate_only_ingress`
  returns before the binding is resolved). Comment only; no code or behaviour
  change.
  Campaign LAST-MILE-MATCHING-2026-11-30, M-DOC-GATE-KEY.
- **PROCESSES line identity is the Odoo material profile id (2026-11-30).**
  `app/engines/polymer_capability.py` now keys each `processed_polymers` line
  on the bare decimal string of `plasticos.material.profile.id` (the profile
  dict's `id`). `capability_id` is no longer a line key and never reaches the
  wire. A profile without a usable `id` (missing, `None`, `False`, bool, empty,
  non-decimal, or a many2one-shaped value) is skipped, never keyed on a guess.
  A list is treated as Odoo profiles when any member carries `polymer` or
  `polymer_id`; when every profile in such a list is skipped,
  `processed_polymers` is omitted from the shaped fields rather than sent as
  `[]`. An admitted empty list is still sent as `[]`; wire-shaped lists and
  non-plasticos domains are unchanged. The identity is stated in
  `docs/contracts/data/graph-schema.yaml` (PROCESSES `line_identity`) and
  pinned by `tests/contracts/test_processes_line_identity_contract.py`.
  Campaign LAST-MILE-MATCHING-2026-11-30, slice L5 (D1).
- **OpenAPI `EnrichRequest` states that unknown members are accepted and ignored (2026-12-01).**
  `docs/contracts/api/openapi.yaml` declared `EnrichRequest` with
  `additionalProperties: false`, but the model (`app/models/schemas.py`) sets
  no `extra` policy, so the runtime accepts unknown members and drops them. The
  document now matches the runtime: `additionalProperties: true`, the rule
  stated in the schema description, and the `x-source-file` line corrected to
  the class. `tests/contracts/test_enrich_request_extra_policy.py` pins the
  model policy and the document to each other, and
  `test_enrich_request_identity.py` no longer asserts the closed schema the
  runtime never had. Documentation and tests only; no runtime change. Refusing
  unknown members is a public-contract change left to the operator.
  Campaign LAST-MILE-MATCHING-2026-11-30, M-OPENAPI-EXTRA.

- **Deep nightly CI test re-pinned to `make test-fast` (2026-12-01).**
  Every deep `workflow_dispatch` (`mode=apply`) since 2026-11-27 failed on one
  test, `tests/ci/test_sonar_analysis_truthfulness.py::
  test_coverage_comes_from_the_single_test_run_and_is_required`. It pinned the
  Test Suite step `make test PR_FAST_COVERAGE_XML=coverage.xml`, which #403
  renamed to `make test-fast ...`; `tests/ci/` was not in the pull-request
  selection, so only the nightly ran it. The test now pins the step `ci.yml`
  runs; every other assertion (one test run, the fail-closed coverage upload,
  the Sonar download) is unchanged. `tests/ci/` now joins the pull-request
  selection (`Repo.mk` `repo-test-fast`, a literal path in place of its one
  named file there), so a workflow change that breaks a CI-contract test fails
  its own pull request. The `ci.yml` trigger comment no longer claims the
  schedule runs the deep plan: it runs the PR selection, and the full catalog
  runs only on a Core-scheduler dispatch with `mode=apply`. No job, trigger or
  condition change; the 02:23Z schedule stays.
  Campaign LAST-MILE-MATCHING-2026-11-30, M-NIGHTLY, M-NIGHTLY-2.

### Added
- **PlasticOS 0.6.3: buyer lines in full mode under CEG's two-writer contract
  (2026-11-30, L5).** **#455 never deploys without L5-GUARD #473; deploy order
  option A: EIE (#455 + #473) → CEG flags + writer map → Odoo sync shadow then
  live; CEG guard #639 is merged at 4bbd5bfc.** **Deploy status: requires L5-GUARD in the same deploy;
  requires CEG's unlive-contract refusal on the target CEG; CEG flags may
  follow.** This change is not safe without L5-GUARD: against a CEG whose
  two-writer flags are off, EIE's enriched values overwrite Odoo's observed
  values and the legacy keyed delete removes Odoo's PROCESSES lines.
  With both guards merged, Odoo's data is protected in any order: L5-GUARD
  sends no shared field to a CEG that has not proven the contract live, and
  CEG's default-on refusal rejects any enriched batch while precedence is off.
  The orders differ only in what enrichment is lost. Recommended order (A):
  EIE with this change and L5-GUARD, then CEG's flags and writer map, then
  Odoo-to-graph sync; nothing is lost within L5-GUARD's deferral bound.
  Alternative (B), CEG flags first: each legacy (0.6.2) row is refused once
  (`line_provenance_absent`), and its intent becomes `failed_terminal` after
  that one attempt and is never re-driven (`packet_router.py`,
  `side_effect_coordinator.py`, `pg_store.py`). The bound, as built in L5-GUARD #473:
  per tenant at most 10,000 deferred intents
  (`L9_GRAPH_SYNC_DEFERRED_MAX_COUNT`, default 10000) and none older than 30
  days (`L9_GRAPH_SYNC_DEFERRED_MAX_AGE_DAYS`, default 30.0), set in
  `app/core/config.py`. Past either bound the oldest intent is dropped as
  `failed_terminal` with `deferral_bound:count` or `deferral_bound:age`. The
  operator reads the OTel counters `eie_graph_sync_deferred_total` and
  `eie_graph_sync_deferred_dropped_total` (meter `eie.graph_sync`, attributes
  tenant and reason) and the log events `graph_intent_deferred_count` (per
  tenant: deferred, dropped, oldest_seq, oldest_age_seconds),
  `graph_intent_deferred_dropped` (warning) and `graph_intent_deferred_replayed`. Not covered: intents
  already `failed_terminal` before the upgrade are not replayed. The supported
  re-drive is a new converge per affected entity; no bulk re-drive exists
  (`POST /v1/converge/batch` runs the convergence loop only and does not reach
  the graph-sync leg). Known exception until lane L5-C-F1 merges (it is held
  until after this change): when a converge request targets
  `processed_polymers`, the provider can echo the request entity's own list,
  and that admitted list is sent as EIE lines labelled `enriched`; L5-GUARD
  does not block that path. Operator decision D1: Odoo and EIE both write buyer lines
  to CEG. Revision `55e337c9` (published through `scripts.domain_spec_operator`)
  declares on the Facility row `sync_version: int` and `line_provenance:
  enum[observed, enriched]` (EIE always sends `enriched`); on
  `processed_polymers` items `provenance: enum[observed, enriched]`; the
  `F_provenance` companion of every governed Facility field EIE sends; and on
  the facilities childsync `edgeidentity: line_id` and `edgeproperties:
  [line_id, direction, form, provenance]`, exactly as CEG declares them. Every
  governed field declares `syncobserved: false`: for PlasticOS only, EIE never
  sends an observed value (decision M-F11 reverses the observed fallback of
  2026-11-24; other domains keep it), so a row never carries `observed`.
  Pinned to CEG `296082d69f7c` (#612, `Facility.line_provenance`); the pair
  check passes, and `tests/fixtures/ceg/plasticos.pair.json` records it as a
  diagnostic compatibility verdict only (exit 2, CEG approval Unknown, not
  release-ready until CEG's reviewed receipt exists).
  Tests pinning 0.6.2 now pin the full-mode behaviour;
  `tests/unit/test_plasticos_full_mode_two_writer.py` witnesses the row EIE
  hands the Gate SDK.
- **Rows declaring `line_provenance` carry it as `enriched` (2026-11-30).**
  Under CEG's FROZEN two-writer contract v1 (operator decision D1), when an
  endpoint's row schema declares the row property `line_provenance`,
  `sync_field_set` stamps `line_provenance: enriched` on every row it sends. The
  echo guard never drops it from a row that still has a value. It also disables
  the observed fallback of every item-provenance (`map` / `list<map>`) field of
  that row, so each item's `provenance` equals the row's. The property is row
  metadata, never selected as a value field. A row with no value field still
  sends nothing. Scalar `F_provenance` companions and `sync_version` are
  unchanged. Undeclared, the field set is byte-identical to before.
- **`syncobserved: false` opts a full-mode sync field out of the observed
  fallback (2026-11-30).** Under operator decision D1, the consumer and EIE both
  write some fields to CEG. For a full-mode field whose declaration carries
  `syncobserved: false`, `sync_field_set` sends only an admitted, non-graph-origin
  value (`enriched`). Otherwise it sends nothing and never re-emits the
  consumer's observation. The default stays `true`. Legacy fields and syncs
  without a row schema are unchanged. The key is EIE-only and is not part of
  the CEG-compared typed shape.
- **Converge results reach CEG, detached from the answer (2026-11-15).** A
  `completed` canonical converge now syncs its admitted `fields` (v2: exactly
  the `field_evidence` entries with `admitted: true`; v1: `fields` after the
  schema cut) for the resolved identity through the existing Gate `sync` path.
  The graph leg is deferred by the side-effect coordinator
  (`defer_graph_sync`) and started only after the answer is decided
  `completed` (`schedule_graph_leg`), outside the request deadline, so E14
  holds: zero awaited Graph calls on the converge path. A sync failure never
  changes the answer and leaves the key pending for its graph leg; one leg per
  key is in flight at a time, so a retry never double-syncs. Failed, degraded
  and non-durable converges sync nothing. Flag `converge_graph_sync_enabled`
  (env `CONVERGE_GRAPH_SYNC_ENABLED`), default on.
- **A non-boolean `syncobserved` is refused at spec publication
  (2026-11-30).** `domain_spec_schema.validate_spec` now rejects a property
  declaration whose `syncobserved` is not a JSON boolean (`"false"`, `0`, `null`,
  a list), with an error naming the property path, beside the existing
  `evidenceonly` check. An absent key stays valid. The runtime read in
  `sync_field_set` keeps failing closed as defence in depth. Every published
  PlasticOS revision and every test cartridge still validates.
- **D-9 verified label for observed relationships (2026-11-11).** CEG's
  cross-check has merged (Cognitive.Engine.Graphs #422, closing #386): CEG
  refuses an observed row whose `observed_association` its own `observedfrom`
  does not declare. A `SYNCED` result whose row carried the association is now
  `mapping_verification = ceg_verified_observedfrom`
  (`MAPPING_VERIFIED_BY_CEG`); every other result stays
  `eie_mirror_unverified_by_ceg`. Reachable only with
  `observed_association_send_enabled` on, which still defaults off.
  `docs/contracts/dependencies/constellation-gate.yaml` 2.1.0 records it and
  now states that CEG's typed row validation shipped in
  Cognitive.Engine.Graphs #454 (it previously said the change was still
  landing); the plasticos spec comment, `spec_types` and the observed-producer
  docstrings say the same.
- **`graphonly: true` declaration key (2026-12-01).** A domain property
  declaration can mark a property graph-only: EIE may enrich it and sync it to
  CEG, but it is never a CRM-mapped field (M-L10-GO D10-3). Publication refuses
  a non-boolean `graphonly` with the property path; absence means `false`. The
  generic helper `spec_types.graph_only_properties` returns a node's graph-only
  properties. The key is EIE-only and not part of the CEG-compared typed shape.
- **Per-request graph-only toggle and cost attribution (2026-12-01).** Converge v1
  and v2 accept `graph_only_targets: bool` (lane L10-e, M-L10-GO (2)). When it is
  OFF, or absent, the loop plans no target that its domain node declares
  `graphonly: true`. When it is ON, those targets are planned as usual. A
  non-boolean value is refused. Each run records the effective toggle,
  `tokens_crm_targets`, `tokens_graph_only_targets` and `attribution` in
  `feature_vector.cost_attribution`, which the durable result persists. A pass
  carrying both target sets is split in proportion and marked `proportional`.
  CRM-mapped fields and the v1 answer contract are unchanged.
- **Per-field `X_confidence` on converge v1 (2026-12-01).** Lane L10-c2
  (M-L10-GO D10-2, M-A2, M-L10-A2C2; CEG addendum A2 (b)). L10-c sent
  `X_confidence` only from a v2 answer's `field_evidence`, so v1 runs (the Odoo
  and Salesforce path) sent none. On a completed v1 run the loop now hands the
  graph leg EIE's consensus field score for each admitted provider field
  (`feature_vector.per_field_confidence`, bounded 0–1 and uncalibrated; ruling
  M-XCONF), only where the tracked value is the admitted value, and the
  labeller sets `X_confidence` under L10-c's rules (an invalid one is omitted
  and logged, never clamped). Inferred and graph-seeded values send none, the
  overall `confidence` is never used per field, a failed or degraded run passes
  none, the v1 answer is unchanged and v2 still reads `field_evidence`.
- **Admitted graph-only fields reach CEG on converge v2 (2026-12-01).** Lane
  L10-a2 (M-L10-GO D10-1, D10-3, M-L10A-SCOPE). A v2 answer is cut to its
  targets inside the loop, so L10-a's capture saw no non-target graph-only
  value there. With the toggle ON, the loop now hands the admitted values that
  cut removes to the graph leg (completed answers only, admission judged on the
  final state as the field evidence is; never an observed or null value), and
  they reach CEG as `enriched` under L10-a's
  exclusions. The v2 answer and its field evidence are unchanged, and v1 is
  untouched.
- **Admitted graph-only fields reach CEG (2026-12-01).** Lane L10-a
  (M-L10-GO D10-1, D10-3). When a converge's `graph_only_targets` toggle is ON,
  any value the loop admitted for a field its domain declares `graphonly: true`,
  and that the request schema does not name, is captured before the v1 schema
  cut and sent to CEG on the same row as `enriched`. It goes through the
  existing full-mode path, so `line_provenance` stamping applies. When the
  toggle is OFF or absent, no graph-only value reaches the field set, including
  one a schema-free answer or the request entity carries. Null and unadmitted
  values never pass, and a v2 answer captures nothing outside its targets. The
  CRM answer, fields without the marker and domains without it are unchanged.
- **Contract gaps TODO-01, TODO-04, TODO-05 closed (2026-11-11).**
  - `docs/contracts/api/openapi.yaml` 2.4.0: the ten `/score/*` routes of
    `app/score/score_api.py` (router prefix `/score`, no `/v1`), with request
    schemas from their Pydantic models, the `ScoreEnvelope` wrapper and each
    operation's payload. Their 500 is documented as what it is today: no code
    configures the five score providers, so every permitted call answers 500.
    `GET /v1/converge/{run_id}` now documents the dict its handler returns.
  - `docs/contracts/data/graph-schema.yaml` 2.0.0: the subgraph EIE's `sync`
    packets produce in CEG's Neo4j, verified live (disposable Neo4j 5.18,
    EIE `notify_graph_sync` → CEG `handle_sync`, tenant `plasticos`). Retires
    the unverified `Entity` / `Polymer` / `EnrichmentResult` /
    `HAS_ENRICHMENT` / `HANDLES_POLYMER` entries, which nothing writes.
  - `docs/contracts/dependencies/_index.yaml`: the enrichment waterfall's
    provider order per domain, as `WaterfallEngine` runs it from
    `config/waterfall_config.yaml` (Perplexity runs last, not first).
  - Drift tests pin each to the code: `test_score_paths_match_score_router`,
    `test_graph_schema_*`, `test_waterfall_order_contract.py`. The three gap
    trackers are strict (`pytest.fail`) once resolved.

### Changed
- **One manifest, one lock (2026-11-11).** `pyproject.toml` (`[project]` +
  `[dependency-groups]` dev, ci, licenses) and `uv.lock` replace
  `requirements.lock`, `requirements-ci.txt` and `tools/lock_requirements.sh`.
  Gate_SDK is a uv git source on tag `v1`; `uv.lock` records the commit
  (`scripts/validate_sdk_pin.py`). CI, the devcontainers, `make setup` and both
  Dockerfiles install with `tools/deps/install_locked.sh` (`uv sync --locked`,
  hash-verified); `Dockerfile` moves to the digest-pinned python:3.12-slim base.
  No runtime package version changed. `.github/dependabot.yml` is the org
  render (uv ecosystem, safe-only).

- **Converge contract v1 (2026-11-13).** `docs/contracts/converge/v1.md`
  specifies the Odoo `converge` request and response. `docs/contracts/api/openapi.yaml`
  2.5.0 and `docs/contracts/data/models/enrichment-result.schema.json` add
  `degraded` to `EnrichResponse.state`: a converge request stopped by its 25 s
  deadline answers `degraded` (previously `failed`). Converge `fields` are now a
  subset of the request `schema`.

### Fixed
- **A two-writer sync ack refuses unknown top-level members (2026-12-01).**
  `parse_sync_ack_v1` (`app/engines/packet_router.py`) now enforces CEG
  addendum A3's member set: a versioned ack may carry only `ack_schema`,
  `rows`, `rows_truncated`, `lines`, the legacy summary members (`status`,
  `entity_type`, `synced_count`, `stale_count`, `undeclared_properties`,
  `unmatched_count`, `rejected_count`) and the A2 member names
  `ack_extensions` and `extensions` (any value; an unknown version or a
  malformed block is still logged and ignored). Any other member makes the
  block malformed: it never confirms a row, which stays retryable as
  `ack_malformed`. Previously an ack with an unknown member confirmed. Row
  classification is otherwise unchanged: it still reads `entity_type` and, for
  a row the ack does not list, `status`, `synced_count` and `rejected_count`. The sets are the named constants
  `SYNC_ACK_CORE_MEMBERS`, `SYNC_ACK_LEGACY_SUMMARY_MEMBERS` and
  `SYNC_ACK_EXTENSION_MEMBERS`; `packet_id`, EIE's own transport annotation
  from `PacketRouter.route`, is exempt. Results without `ack_schema` are
  classified by `status` as before. Campaign LAST-MILE-MATCHING-2026-11-30,
  M-A3.
- **An unknown CEG refusal reason is a refusal; `l9.ceg.sync-ack/v1.1`
  extensions are read (2026-12-01, L5-D2).** Under CEG addendum A2, a row
  listed `refused` with any non-empty string reason is refused (fix and
  resend) and the reason is logged verbatim; lane L5-D had read an unknown
  reason as a malformed block (retryable). `extension_property_rejected` and
  `confidence_invalid` are named. The optional `ack_extensions` block is parsed
  and its captured key names are exposed on `GraphSyncOutcome.captured_keys`;
  a malformed block is logged and never changes the row classification.
  Unknown outcomes and `stale` rules are unchanged; v1-only and
  no-`ack_schema` answers classify as before.
- **CEG `l9.ceg.sync-ack/v1` sync result classified; a stale or refused row is never
  recorded as stored (2026-11-30, L5 D1).**
  With `ack_schema` present, a row CEG lists `refused` is terminal
  (`refused:<reason>`, fix and resend, never a blind retry); a row listed
  `stale` is terminal and never a confirmation (`stale:stale_sync_version`); an
  unlisted row is acknowledged only when `rows_truncated` is false, else it is
  retryable (unknown); `writer_node_unmapped` refuses every row and logs the CEG
  deployment-config fix; a malformed block never confirms. The echo guard's
  settled history excludes refused and stale rows. When a childsync entry
  declares `edgeidentity`, unkeyed line items are dropped (and the field omitted
  rather than sent as `[]`). Answers without `ack_schema` classify as before.
  `docs/contracts/data/graph_sync_intents.md` *Versioned sync result*.
- **`/score/compare` reads the records it is asked to compare (2026-11-11).**
  It read both sides with `score_store.get_score(entity_id, entity_id)` (the
  second argument is the domain slot) and ignored `before_score_id` /
  `after_score_id`; it now reads each by its own id through the new
  `ScoreStore.get_score_by_id`, and a record of another entity is 404. It and
  `/score/explain` also passed a profile to `ScoreExplainer.compare_scores` /
  `explain`, which take none (TypeError). `openapi.yaml` 2.4.1 documents the
  behaviour; `tests/unit/test_score_api_compare_explain.py` pins it. The five
  score providers remain unwired: no `ProfileStore`, `ScoreStore`,
  `DecayScoreStore` or `EntityDataProvider` implementation exists.
- **`node.constitution.yaml` declares the `/score` ingress.** `ingress.rest.base_paths`
  named `/api/v1` and `/v1` but not `/score`, which `app/main.py` mounts.
  `test_every_mounted_route_is_under_a_declared_rest_base_path` now fails when
  a mounted route falls outside the declared base paths, and
  `test_every_declared_rest_base_path_is_mounted` when a declared one is unused.
- **Graph-sync acknowledgment (RV-DOMAIN-RD-07).** `SideEffectReport.graph_synced`
  is set only when CEG acknowledges the `sync` operation (`status: success`,
  `synced_count >= 1`, the intended endpoint). A Gate outage, a worker
  `failure` packet (now raised by `PacketRouter.route` as
  `NodeOperationFailedError` instead of returned as data), a rejected batch, a
  malformed answer or an exception each leave it `False` and record an error.
  A key whose graph leg was not acknowledged stays pending for that leg only,
  so a later permitted call for the same key re-attempts the graph sync
  without re-persisting, re-emitting or re-invalidating
  (`SideEffectReport.graph_retry`). `graph_sync=False` on the canonical
  converge path is unchanged.

### Changed
- **Graph-sync contract per tenant (GRAPH-IDENT-02, PR #248).**
  - The CEG `sync` endpoint and its id property are read from the tenant's own
    spec (`domains/<tenant>/spec.yaml` `sync.endpoints[]`; tenant id == domain
    spec id), the spec CEG validates the same sync against. The payload
    `domain` no longer selects it; a `domain` other than the tenant is logged
    as `graph_sync_domain_is_not_tenant`.
  - `domains/plasticos/spec.yaml` declares CEG's five plasticos sync endpoints
    (`facilities`, `polymerfamilies`, `materialforms`, `supply-opportunities`,
    `buyer-demands`), so plasticos resolves `source=domain_spec`.
  - `Settings.graph_sync_entity_type` / `graph_sync_id_property` default to
    `""` (were `facilities` / `facility_id`): a tenant whose spec declares no
    endpoint is skipped and nothing is sent, unless an operator sets both as
    the labeled fallback (`source=settings_fallback`). Deployments that set
    `GRAPH_SYNC_ENTITY_TYPE` / `GRAPH_SYNC_ID_PROPERTY` explicitly keep it.
  - An explicit node label that no endpoint among several targets is
    ambiguous: nothing is sent (`graph_sync_skipped_ambiguous_contract`). The
    ontology rule applies only when no label is supplied. An enrich whose
    `object_type` is not a CEG `targetnode` (e.g. `Account`) needs
    `node_label` in its payload to be synced.
  - `DomainYamlReader.load` refuses an id outside the tenant grammar
    (`is_legal_tenant_id`) with `ValueError` before building a path, so a
    payload id such as `../x` cannot read a spec outside the domains root.
- **PR #212 audit closure (EIE-212-F001..F004).**
  - `GET /api/v1/ready` answers HTTP 503 while Gate registration is enabled
    but `failed` or `not_attempted`, 200 when `registered` or `disabled`.
    Kubernetes readiness probes (kustomize + helm) read it; liveness and
    startup probes stay on `/api/v1/health`, which remains 200 (F003).
  - The deployment topology is pinned to one replica while
    `GraphReturnChannel` is process-local: kustomize base `replicas: 1` with
    a `Recreate` strategy and no HorizontalPodAutoscaler, Helm
    `replicaCount: 1` with autoscaling off, overlays and the deploy workflow
    no longer raise it. `tests/unit/test_deployment_topology.py` fails if
    any supported deployment re-enables horizontal scaling before the channel
    moves to shared state (F001).
  - `L9_ENRICHMENT_PROVIDER=deterministic` is refused at startup unless
    `L9_ENVIRONMENT` is `local`, `dev` or `test`; the deterministic payload
    names its invented fields in `synthetic_fields`, since an int, float or
    bool cannot carry the `det:` marker (F002).
  - The two application controls this branch introduced take C-09 names:
    `L9_ENRICHMENT_PROVIDER` and `L9_GATE_REREGISTRATION_INTERVAL_SECONDS`
    (F004). Pre-existing unprefixed variables are unchanged.
- **Domain identity registry (EIE-IDENT-02 / EIE-IDENT-03, PR #247).**
  - The domain spec registry is built from `domains/<tenant>/spec.yaml`, one
    spec per tenant (tenant id == domain spec id == Neo4j database name); a
    flat `domains/<name>.yaml` is refused with `domain_registry_refused_flat_spec`.
  - `POST /v1/scan` answers **404** (was 400) for an unregistered domain, the
    status and detail of `POST /api/v1/scan`. Both scans report the registry
    key as `domain_id` and the spec's declared version, so tenants sharing an
    ontology no longer scan as `unknown:0.0.0` with one hash.
  - `POST /v1/scan`, `POST /api/v1/scan`, `POST /v1/converge/{run_id}/approve`
    and `GET /v1/converge/proposals/{domain}` answer **403** unless
    `L9_ENVIRONMENT` is `local`, `dev` or `test`: the X-API-Key binds no tenant.
  - `POST /v1/converge/{run_id}/approve` persists decisions to
    `schema_proposals` before the registry takes the revision (**503** and no
    revision when the store is unavailable). `approved` now counts applied
    fields; a batch that applies none bumps no version. New response field
    `unapplied`. Request body is `{decisions, reviewed_by}`.
  - `GET /api/v1/ready` answers **503** while the registry is `empty`,
    `failed` or `hydrate_failed` (approved revisions could not be replayed).
- **Seam-audit repairs (IB-Odoo_19 -> Gate_SDK -> Constellation.Gate -> EIE).**
  - SDK pin moves to the 1.1.0 release commit
    `2b2f53a28a59bbfb2fa45f5eac32b722d802209a`; every consumer of the
    coordinated set pins the same commit.
  - `GATE_URL` default is `http://localhost:9000`, the port every shipped Gate
    deployment asset uses; `8080` matched nothing.
  - Periodic Gate re-registration (`L9_GATE_REREGISTRATION_INTERVAL_SECONDS`,
    default 300; 0 = register once). A worker Gate marked unhealthy on a
    connection failure recovers without a process restart, and a Gate that
    restarted with an empty registry regains the `converge` route.
  - Kubernetes (kustomize + helm) manifests carry `GATE_URL`,
    `GATE_REGISTRATION_ENABLED=true`, `GATE_INTERNAL_URL` and read
    `GATE_ADMIN_TOKEN` from the `enrichment-credentials` secret; without
    registration Gate had no route to this worker. `.env.example` and the
    env contract document the registration variables.
  - `Dockerfile.prod` pins its base image by digest and installs PyPI
    dependencies from a hash-locked `requirements.lock`
    (`pip install --require-hashes`) that carries the SDK as the hash-verified
    source archive of its release commit; `tools/lock_requirements.sh`
    regenerates it. It
    previously copied a `poetry.lock` that does not exist and could not build.
  - `contracts/converge_request.json` is the exact payload the live Odoo
    builder emits, enforced by a test.
  - The node runtime reads its signing posture from `L9_REQUIRE_SIGNATURE`,
    `L9_SIGNING_KEY`, `L9_SIGNING_KEY_ID`, `L9_SIGNING_ALGORITHM` and
    `L9_VERIFYING_KEYS_JSON`. It never signed a response before, so a Gate
    that verifies worker responses rejected every EIE answer.

### Fixed
- **`confidence` no longer leaks into enriched fields.** Every normalized
  variation carries a `confidence` metadata key, so it won consensus on every
  pass and reached Odoo as an enriched field named `confidence`.
- **`variation_count` is a variation count**, the sum of each pass's planned
  variations, not a token total.
- **Packet router retries send a fresh packet.** Gate's replay guard rejects a
  reused `packet_id`, so every retry of the same packet was a guaranteed 400.
  A 4xx from Gate is no longer retried at all: a missing route or a policy
  rejection does not change on a retry, and every background
  `score-invalidate` against a Gate with no score owner burned three calls
  and two backoff sleeps per converge.
- **`create_all()` works on a fresh database.** `ConvergenceRun.state` declared
  both `index=True` and an explicit `Index("ix_convergence_runs_state")`,
  emitting two indexes with one name.

### Changed (earlier)
- **Gate registration is owned by the Gate_SDK.** The SDK pin moves to
  `bfe6642062a85a720ad8c25e96446d4df1c299ac`, the exact revision consumed by
  green Constellation.Gate PR #14, and `app/services/gate_registration.py` is
  deleted. EIE no longer implements a `POST /v1/admin/register` client, an
  admin-header construction, a registration retry loop, or a Gate status-code
  taxonomy: it supplies node values to `NodeRegistration` and hands them to
  `register_node()`. `metadata.owner=eie` — the sole reason the bespoke client
  existed — is now a first-class SDK field. Explicit lifecycle registration and
  the `gate_registered` readiness signal are unchanged.
- **The node cap EIE advertises to Gate is its own 25 s ceiling**, not the SDK's
  30 s default. Gate bounds a worker with `min(remaining budget, node cap)`, so
  the previous default told Gate to wait on time EIE had already abandoned.

### Fixed
- **`completed` now means durable.** A canonical converge whose PostgreSQL write
  failed still answered `state="completed"` with no `failure_reason`, because
  `_persist_and_sync` was fire-and-forward and the side-effect coordinator
  swallowed the persist exception — Gate turned that into a success and the
  enrichment was lost silently. The once-per-key guard recorded the key anyway,
  suppressing the retry that would have recovered it. Persistence is now a
  precondition of the canonical answer: the failure propagates, no downstream
  effect fires, no completion marker is left, and the handler returns a
  non-completed `EnrichResponse`. Non-canonical callers keep the previous
  fire-and-forward behaviour.
- **Idempotency is scoped to the tenant.** `enrichment_results.idempotency_key`
  carried a global `UNIQUE` and was looked up by key alone. An idempotency key is
  caller-chosen and unique only within its own tenant, so two tenants using the
  same string collided: the second tenant's converge resolved to the first
  tenant's stored enrichment and was reported complete against a row it does not
  own. Migration `002` replaces `UNIQUE(idempotency_key)` with
  `UNIQUE(tenant_id, idempotency_key)`, and the lookup now requires a tenant.
- **`alembic upgrade head` now commits.** `run_async_migrations` configured the
  context in one `run_sync` call and ran the migrations in a second lambda that
  discarded its connection, with no `context.begin_transaction()` — alembic
  logged `Running upgrade  -> 001` and exited 0 against a database left with zero
  tables. The shape now follows alembic's own async template.
- **EIE honours the upstream operation budget.** `handle_converge` called
  `Deadline.start(25)` unconditionally, so a dispatch packet carrying 2 s of
  remaining budget still opened a fresh 25 s operation. The effective budget is
  now `min(EIE ceiling, packet budget)`, read from the `header.timeout_ms` Gate
  bounds and the SDK passes to a three-parameter handler.
- **`scripts/validate_sdk_pin.py`** enforced the retired `a770e853` pin and never
  checked `requirements-ci.txt`, where CI resolves the SDK from.
- **The canonical converge contract is EnrichRequest in, EnrichResponse out.**
  `handle_converge` serves the payload the live Odoo producer emits
  (`entity` + `object_type` + `objective` + `max_variations`, identity on
  `entity["id"]`) by validating it as an `EnrichRequest` and returning
  `EnrichResponse.model_dump()` — no translation in either direction.
  Previously that payload was claimed by an adapter written for an older
  `entity_snapshot` dialect, which dropped `entity["id"]`, replaced the caller's
  `objective` and `object_type` with its own, reinterpreted `max_variations` as
  passes, and truncated the response `fields` to the eight partner keys. The
  adapter now matches the compatibility shapes only (`entity_snapshot`, or a
  top-level `entity_id`), so there is exactly one canonical contract.
- **Canonical Odoo converge is bounded end-to-end.** Odoo waits 30 s through Gate;
  EIE now finishes the complete request inside 25 s, holding 2 s back for response
  and error propagation.
  - The `timeout` threaded into `app/services/perplexity_client._sync_call` was
    accepted and never referenced, so `chat.completions.create()` ran under the
    Perplexity SDK default `Timeout(connect=5.0, read=900, ...)`. It is now applied
    to the real request via `with_options(timeout=..., max_retries=0)`.
  - The SDK's default `max_retries=2` compounded EIE's own 3-attempt loop into up to
    9 HTTP requests per variation. The pooled client is constructed with
    `max_retries=0` and every request re-asserts it: EIE is the sole retry owner.
  - New `app/services/request_deadline.py` — a monotonic deadline with a reserved
    tail, shared by the whole request. Each provider attempt is sized from what is
    left of it (capped at 20 s), and neither the retry loop nor the convergence loop
    starts work the remaining budget cannot cover.
  - The 25 s `asyncio.wait_for` wrapped only `run_convergence_loop`; domain-context
    loading, persistence and response assembly ran outside it. It now covers the
    complete operation — on the canonical branch, which is the one production takes.
  - Deadline exhaustion answers in `EnrichResponse` semantics (`state="failed"` with
    a `failure_reason`), which is what the reserved 2 s tail is for. Odoo's mapper
    derives its status from `state`, so a non-completed state routes the run to its
    own degraded handling; no Odoo-specific error envelope is invented.

### Added
- `odoo_modules/plasticos_research_enrichment/` — Odoo module v19.0.2.0.0 with async
  Perplexity enrichment pipeline, entropy engine, synthesis engine, and inference bridge
- Repo foundation files: LICENSE, CHANGELOG, SECURITY, GUARDRAILS, ARCHITECTURE, TESTING

### Changed
- **Graph sync is excluded from the canonical converge path.**
  `SideEffectCoordinator.commit_after_enrich` takes `graph_sync: bool = True`; both
  converge branches pass `False`. `notify_graph_sync` awaits up to three Gate attempts at
  a 30 s client timeout with backoff — 93 s worst case — which previously turned a
  *successful* enrichment into an `execution_timeout` for Odoo whenever Graph was
  degraded. Required EIE persistence stays synchronous; nothing is queued, deferred,
  or handed to a background task, and every other caller keeps prior behavior.
- **Feature-flag activation (full-throttle, test-proven).** Flipped 10 off-by-default
  flags to `true`; the flip was validated in an isolated worktree against the unit
  suite (baseline PASS → activated PASS, 0 regressions):
  - Enrichment dependency contracts `docs/contracts/dependencies/{apollo,clearbit,hunter,zoominfo}.yaml`
    `enabled: false → true` (descriptive attestation; runtime call still gated by the
    provider's `*_API_KEY` + `config/provider_config.yaml` — no live API call is turned
    on by this flip). Inline comments reconciled to state the real gate.
  - `config/enrichment_sources.yaml` `linkedin.enabled: false → true` (descriptive
    catalog; file is not imported by any module).
  - `infra/k8s/helm/enrichment-api/values-dev.yaml` `ingress`, `autoscaling`, `pdb`
    `enabled: false → true` (dev overlay only).
  - `monitoring/loki/loki-config.yaml` `auth_enabled: false → true` (Loki multi-tenant
    mode — **operators must send `X-Scope-OrgID` from Promtail/Grafana or log ingestion
    breaks**) and `analytics.reporting_enabled: false → true` (anonymous usage telemetry
    to Grafana Labs).

### Removed
- `.coderabbit.yaml` `auto_review.auto_pause_after_reviewed_commits` — removed so
  CodeRabbit never auto-pauses PR review (the default is "no pause"; the explicit key
  was redundant and read as a dangerous auto-behavior toggle).

### Security
- Held `GF_USERS_ALLOW_SIGN_UP=false` in `docker-compose.yml` (Grafana self-signup
  stays **off**) — deliberately excluded from the activation above.

---

## [2.3.0] — 2026-08-05

### Added
- **Explicit Gate registration lifecycle (TASK-003).** `app/services/gate_registration.py`
  builds the Gate admin-registration payload in-process and POSTs it to
  `{gate_url}/v1/admin/register?overwrite=true` during startup. Registration is
  feature-flagged (`gate_registration_enabled`, default `false`) and non-fatal:
  any failure is caught and surfaced, never crashing startup. New Settings fields:
  `gate_registration_enabled`, `gate_internal_url`, `gate_admin_token`.
- `HealthCheckResponse.gate_registered` (`bool | None`) surfaces registration
  outcome; `/api/v1/health` reports `status="degraded"` when registration failed.
- Canonical converge contract fixtures `contracts/converge_request.json` and
  `contracts/converge_response.json` with conformance tests (TASK-005).

### Changed
- **Version alignment to 2.3.0.** Reconciled lagging `2.2.0` declarations
  (`pyproject.toml`, `app/__init__.py`, `HealthCheckResponse.version`,
  k8s kustomize `app.kubernetes.io/version`, Helm `Chart.yaml`
  `version`/`appVersion`, and the `docs/FILE_INDEX_FOR_AGENTS.md` /
  `docs/INVARIANTS.md` VERSION headers) with the runtime literals already at
  `2.3.0`. The `EnrichResponse.inference_version` (`v2.2.0`) is a distinct
  contract-asserted artifact and is intentionally unchanged.

---

## [2.2.0] — 2026-03-30

### Added
- Universal domain-aware entity enrichment API (Salesforce + Odoo single ingress)
- Convergence controller with confidence tracking and cost tracking
- N-ary inference engine with rule engine and grade engine
- GDS scheduler integration
- OpenTelemetry instrumentation (OTLP/gRPC export)
- Waterfall enrichment pipeline with auto-register
- Schema proposer and uncertainty engine

### Changed
- Migrated to pydantic-settings v2
- Upgraded to FastAPI 0.115+

---

## [2.0.0] — 2026-01-15

### Added
- Initial enrichment orchestrator
- Perplexity sonar-reasoning integration
- Redis caching layer
- Graphiti knowledge graph sync client
