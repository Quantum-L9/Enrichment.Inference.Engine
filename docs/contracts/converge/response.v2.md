# Converge response v2

| | |
|---|---|
| Status | **FROZEN 2026-11-13** by the CTO integration session `session_017xwbxxupo1nc2CvFZN6ewa`. A change is a new revision, not an edit. **Not implemented:** nothing in `app/` emits it yet. **Correction 2026-12-22 (status only; the contract is unchanged):** implemented. `app/engines/convergence/field_evidence.py` holds the constant (`RESPONSE_CONTRACT_V2`) and the evidence checks, and `app/engines/convergence_controller.py` (`_as_response_v2`, `deadline_response_v2`) answers a v2 request (`app/engines/converge_request_v2.py`) in v2. |
| Contract id | `eie.converge.response/v2`, paired with the request constant `eie.converge.request/v2`. |
| Extends | The v1 converge response: `app.models.schemas.EnrichResponse`, `docs/contracts/converge/v1.md`, canonical fixture `contracts/converge_response.json`. |
| Sibling contracts | `request.v2.md` (campaign A) and `v1.md` (campaign C). This file does not define them. |
| Transport | Payload of a `TransportPacket` answered through Gate. This file defines a payload, not a transport or a route. |
| Examples | `docs/contracts/converge/examples/response.v2.*.json`. Synthetic data only. |

## 1. What v2 adds

v1 answers "what value" per field (`fields`) and one aggregate `confidence`.
It cannot say **what kind of evidence** stands behind a value, so a consumer
cannot tell a value its own system of record supplied from one a provider
asserted, and a field with no evidence is indistinguishable from a field that
was never asked for.

v2 is **additive**. Every v1 key keeps its name, type and meaning. Three
top-level keys are added:

| Key | Type | Meaning |
|---|---|---|
| `contract_version` | string | `eie.converge.response/v2`. Absent means the payload is v1. |
| `field_evidence` | object, field name → FieldEvidence | One entry per requested field (section 2). |
| `proposals` | array of TypedProposal | Reviewable groupings of fields about one subject (section 5). |

A v1 consumer that ignores unknown keys reads a v2 payload exactly as it reads
v1 (section 7).

## 2. FieldEvidence

| Key | Type | Required | Meaning |
|---|---|---|---|
| `state` | string | always | Evidence state (section 3). |
| `admitted` | boolean | always | `true` exactly when the field's value is in the top-level `fields`. |
| `value` | any JSON value | for `observed`, `inferred`, `external_claim`; **forbidden** for `unknown` and `conflicting` | The value. Equals `fields[name]` when `admitted`. |
| `unit_status` | string | whenever `value` is present | `stated`, `not_applicable` or `unknown`. |
| `unit` | string | exactly when `unit_status` is `stated` | Unit of `value`, as the source stated it. No conversion is implied. |
| `confidence` | number in [0, 1] or `null` | always | Field confidence (section 4). `null` for `unknown` and `conflicting`, and for `observed` unless the consumer stated one. |
| `sources` | array of Source | always; non-empty for `observed` and `external_claim` | Where the value came from. |
| `derivation` | Derivation or `null` | non-null exactly when `state` is `inferred` | How the value was derived. |
| `identity` | Identity | always | Which subject the field describes. |
| `conflict` | Conflict or `null` | non-null exactly when `state` is `conflicting` | The disagreeing candidates. |
| `unknown_reason` | string or `null` | non-null exactly when `state` is `unknown` | Why there is no value. |

**Source**

| Key | Type | Meaning |
|---|---|---|
| `source_type` | string | `request_entity`, `request_observation`, `provider` or `kb`. |
| `source_ref` | string | Resolvable reference inside that source type: an entity field path, an observation id, a provider reply id, a KB fragment id. |
| `method` | string | How the source produced the value, for example `consumer_supplied` or `provider_reply`. |
| `independent` | boolean or `null` | Whether this source is independent of the others listed. `null` means unknown, which is the only value EIE can state today: no provider reply carries per-field provenance. |

**Derivation**

| Key | Type | Meaning |
|---|---|---|
| `method` | string | Rule or procedure name. |
| `rule_or_model_version` | string | Version of that rule or model. Required: an inference without a version is not traceable. |
| `inputs` | array of string | Names of the fields the value was derived from. Each must have its own `field_evidence` entry. |
| `kb_fragment_ids` | array of string | KB fragments consulted; a subset of the top-level `kb_fragment_ids`. |

**Identity**

| Key | Type | Meaning |
|---|---|---|
| `subject_ref` | string | The consumer's identifier for the subject, echoed from the request (`entity.id`). EIE never mints one. |
| `subject_type` | string or `null` | Echo of the request's `subject.type`. Opaque to this contract; `null` when the request carries no `subject`. Never derived. |
| `role` | string or `null` | Echo of the request's `subject.role`. Opaque to this contract; `null` when the request states none. Never derived. |

`subject_type` and `role` are carried, not interpreted. This contract names no
industry, role or entity type; the examples use values a domain spec would
declare.

**Conflict**

| Key | Type | Meaning |
|---|---|---|
| `candidates` | array, at least 2 | Each has `value`, `unit_status`, `unit` (when stated), `confidence` (number or `null`) and `sources`. Candidate values are pairwise different. |
| `resolution` | `null` | Always `null` in an EIE response. EIE reports a conflict; it does not resolve one. |

## 3. Evidence states

| State | Meaning | Value present | May be admitted |
|---|---|---|---|
| `observed` | The consumer supplied the value in the request (the entity, or an observation in the v2 request). EIE repeats it as evidence; EIE did not establish it. | yes | **never** |
| `inferred` | A versioned deterministic rule derived the value from other fields of this response. | yes | yes |
| `external_claim` | A source outside the consumer and outside EIE's rules asserted the value. Nothing in this response verifies it. | yes | yes |
| `conflicting` | Sources assert different values and no rule in this contract picks one. | no (see `conflict.candidates`) | **never** |
| `unknown` | No usable evidence. | no | **never** |

Rules that hold for every response:

1. **No upgrade.** An inference whose inputs include an `external_claim` is
   `inferred`, and its `derivation.inputs` names that input, so the weaker
   basis stays traceable. Nothing becomes `observed` by being repeated,
   agreed with or inferred from.
2. **Unknown and conflicting are never coerced.** They carry no `value`, no
   default, no placeholder and no best guess, and they never appear in `fields`.
3. **A state describes evidence, not acceptance.** A value below its field
   threshold keeps its real state with `admitted: false`. It is not relabelled
   `unknown`: the evidence exists, it was not strong enough.
4. **`observed` is scoped to the request, and is evidence only.** It says the
   consumer sent the value. It does not say the value is true, current or
   verified. It is never admitted: v1 `fields` holds only values the run
   produced (enriched, inferred or graph-seeded;
   `app/engines/convergence_controller.py::_assemble_convergence_response`),
   and v2 keeps that. Echoing a request value into `fields` would present the
   consumer's own input back to it as a new result. Admission governs this
   response only: since the operator ruling of 2026-11-24 the converge graph
   leg also syncs observed values, each labelled `observed` and never
   `enriched` (`docs/contracts/data/graph_sync_intents.md` *Field set and
   provenance*). Nothing in this response changes because of it.
5. **One state per entry.** When a source asserts a value for a field the
   request also supplied, the entry reports the produced value (`inferred` or
   `external_claim`) and may list the request among its `sources`; a
   disagreement between them is `conflicting`.

`unknown_reason` is one of `no_evidence`, `source_unavailable`,
`budget_exhausted`, `not_attempted`.

Relation to `contracts/feature_evidence` (`value_state`): the two vocabularies
overlap on `observed`, `inferred`, `unknown` and `conflicting`. Whether
`external_claim` here is the same thing as `reported` there is **Unknown**;
this contract declares no equivalence and no mapping.

## 4. Confidence

- `field_evidence[*].confidence` is the per-field score the consensus engine
  already computes: a **bounded, uncalibrated score** in [0, 1]. It is not a
  probability and not an accuracy estimate, and this contract does not let a
  consumer present it as either.
- A source that states no confidence contributes none. Missing, boolean,
  non-numeric and non-finite confidence is unusable; it is never defaulted to a
  positive number. `unknown` and `conflicting` carry `confidence: null`.
- EIE does not score a value it did not assess. An `observed` field carries the
  confidence the consumer stated with it, or `null`; EIE never assigns one, and
  in particular never assigns 1.0 for "the consumer said so".
- The top-level `confidence` and `uncertainty_score` keep their v1 meaning and
  the uncertainty policy that governs them (`D9-v2`,
  `app/engines/convergence/confidence_tracker.py`). v2 changes neither the
  formulas nor the population: readiness and both uncertainty scores are
  measured over the tracker's deciding fields (the requested fields when the
  request names a schema), a field is ready only when its value is present and
  its effective confidence meets its own threshold, a `null` confidence has
  effective confidence 0, and no aggregate overrides that.
- The examples follow those formulas: `uncertainty_score` is
  `10 * (1 - mean effective confidence)` over the requested fields, and
  `confidence` is the mean confidence of the fields in `fields`.

## 5. TypedProposal

A proposal groups fields about one subject for human review. It carries no
values of its own; it points at `field_evidence` entries.

| Key | Type | Meaning |
|---|---|---|
| `proposal_id` | string | Unique within the response. |
| `proposal_type` | string | Domain-declared kind of proposal. Opaque to this contract. |
| `identity` | Identity | The subject the proposal is about. Every referenced field has the same `identity`. |
| `fields` | array of string | Names of `field_evidence` entries, **including** `unknown` and `conflicting` ones, so a reviewer sees what is missing. |
| `admitted_fields` | array of string | The subset with `admitted: true`. |
| `review` | object | `required` is always `true`. `reasons` lists why, drawn from `contains_external_claim`, `contains_inferred`, `contains_conflict`, `contains_unknown`, `contains_unadmitted` (an `inferred` or `external_claim` field below its threshold). |

A proposal is a proposal. EIE writes nothing to the consumer's system; converge
performs no writeback in v1 and v2 does not add one.

## 6. Fail-closed semantics

**Producer.** A v2 response is valid only when all of these hold. A producer
that cannot satisfy them returns `state: "failed"` with a `failure_reason`
rather than a partial v2 body.

1. `field_evidence` has exactly one entry for every field the request asked
   for. A requested field with nothing to report is an explicit `unknown`
   entry, never a missing key. Entries for fields the request supplied but did
   not ask for are allowed; they are always `observed`.
2. The keys of `fields` are exactly the entries with `admitted: true`, and each
   `fields[name]` equals that entry's `value`.
3. Every entry satisfies the presence rules of section 2 for its state.
4. `state` is `completed`, `degraded` or `failed`, as v1 defines them.
   - `failed`: `fields` is empty, `proposals` is empty and no entry has
     `admitted: true`. Evidence gathered before the failure may still be
     listed, unadmitted.
   - `degraded` (the deadline stopped the run): as v1, `fields` is empty or a
     partial subset, and rule 2 still holds for whatever it contains.
     `proposals` is empty: a partial result is not a proposal.
5. `proposals` is always present, possibly empty.

**Refusals.** A request that does not resolve is refused as a whole: `state`
is `failed` and `failure_reason` begins with one of the codes below. A refusal
is never `degraded`: a request that did not resolve was never run. The first
thirteen codes and their conditions are the table in `request.v2.md` section 5;
this contract adopts them unchanged and adds the last.

| Code | Condition |
|---|---|
| `unsupported_contract`, `invalid_request`, `conflicting_members`, `cartridge_not_found`, `cartridge_refused`, `cartridge_pin_mismatch`, `tenant_cartridge_mismatch`, `node_not_declared`, `target_not_declared`, `target_type_mismatch`, `duplicate_target`, `subject_not_declared`, `subject_target_mismatch` | As defined in `request.v2.md` section 5. |
| `v2_member_without_contract` | The request carries a v2 member but not the `eie.converge.request/v2` contract constant. |

**Consumer.**

1. A payload without `contract_version` is v1. Do not read v2 meaning into it.
2. An unrecognized `contract_version`, an unrecognized `state`, a requested
   field with no entry, or an entry that breaks section 2: reject the evidence
   for that response. Do not repair it, default it or fall back to `fields`
   alone as if it were evidenced.
3. Never write an `unknown` or `conflicting` field. Never treat `admitted` as
   verification, and never treat `observed` as more than "the request said so".

## 7. Compatibility with the v1 consumer

The v1 Odoo mapper (`IB-Odoo_19`
`plasticos_gate/services/gate_mappers.py::map_converge_response`) reads the v1
keys by name and keeps the whole payload as `raw`. For a v2 payload it
therefore produces the same result as for the v1 payload with the same v1 keys:
`status` is `ok` only for `state: "completed"` with no `failure_reason`,
`final_fields` is `fields`, and `field_evidence` and `proposals` are reachable
only through `raw`. Because `fields` holds admitted values only (section 6),
that mapper can never see an `unknown` or `conflicting` field as a value.

This is checked on the EIE side against vendored expectations
(`tests/fixtures/odoo_parity/`, separate change). It is a parity check of
fixtures, not proof that a running Odoo persists v2 evidence: Odoo does not
read `field_evidence` today.

## 8. Examples

| File | Shows |
|---|---|
| `examples/response.v2.supplier-material.json` | Evidence-only `observed`, `external_claim`, `inferred`, an unadmitted `external_claim`, and an explicit `unknown`. |
| `examples/response.v2.supplier-facility.json` | Stated units, `not_applicable` units, an admitted contact field. |
| `examples/response.v2.buyer-material.json` | A `conflicting` field with two candidates and no resolution. |
| `examples/response.v2.buyer-facility.json` | An `inferred` field whose input is an `external_claim`. |
| `examples/response.v2.failed.json` | A failed run: nothing admitted, no proposals. |

## 9. Decisions at the freeze

1. **`external_claim` and FeatureEvidence `reported`.** Whether they are the
   same state stays explicitly **Unknown**. No equivalence, no mapping.
2. **Subject.** `identity.subject_type` and `identity.role` echo the request's
   `subject.type` and `subject.role`.
3. **`proposals`** is always present, possibly empty.
4. **Known consequence, not a defect.** A field the request both asks for and
   supplies, and that no source speaks to, is `observed` with `null`
   confidence. Under `D9-v2` it is a deciding field with effective confidence
   0, so it is never ready. v2.0 keeps `D9-v2` unchanged; this is intended.
   The examples avoid the case: their `observed` fields were supplied, not
   requested.
5. **`independent`** ships as an explicit `null` wherever independence is
   unknown. It is stated, not omitted.

## 10. Revision 1 (2026-11-13, additive, CTO)

Frozen by the CTO integration session `session_017xwbxxupo1nc2CvFZN6ewa`. The constant
stays `eie.converge.response/v2`. The revision lets a consumer answer from the response
alone: which record it is about, the state of each field, what supports each value, and
which cartridge revision and field definitions governed the result.

### 10.1 `resolution` (required on every v2 response whose request resolved)

What EIE actually loaded. This is not an echo of the request: the request's `version` and
`sha256` pins were checked against these values before any provider call.

| Key | Type | Meaning |
|---|---|---|
| `cartridge_id` | string | The loaded cartridge. |
| `cartridge_version` | string | Its loaded version. |
| `cartridge_sha256` | string or null | Always present, even when the request pinned only `version`. The digest of the published `spec.yaml` bytes actually served, or null when the revision served is unpublished: in `local`, `dev` and `test` environments the reader serves the checked-in cartridge unpublished when the tenant has no `current.json` and the reader has not taken the published path for it earlier in the process (a `current.json` that was refused counts) (`app/main.py` `require_published`; `app/engines/domain_yaml_reader.py` `load`; `app/engines/converge_request_v2.py` `resolution_echo`). |
| `node` | string | The node the entity was resolved as. |

It is absent only on a refusal (section 6 codes), where nothing was resolved.

### 10.2 `field_evidence[*].declaration` (required)

The cartridge's declaration for that field, exactly as loaded: a declaration object in the
shared typed syntax (`app/engines/spec_types.py`), plus the declared `unit` when the
cartridge states one. A field without a declaration cannot have an entry, because
undeclared targets are refused.

### 10.3 Source additions

- `source_type` gains `graph`: a value seeded from the graph return channel.
- A `provider` source may carry `citations`: an array of URL strings the provider returned
  for the whole reply, with `citation_granularity: "reply"`. They support the reply as a
  whole. They are never presented as proof of one specific field, because providers do not
  attribute citations per field.

## 11. Revision 2 (2026-12-05, additive, flag-gated)

Campaign `eie-domain-neutral-dogfood`, lane E5 (OD-4). The constant stays
`eie.converge.response/v2`.

**Default off.** Every member below appears only while
`L9_OBSERVATION_PREMISES_ENABLED` is on (`Settings.l9_observation_premises_enabled`,
default `false`). With it off, a response is byte-identical to Revision 1, and a
consumer that ignores unknown members reads every response exactly as before.
`L9_OBSERVATION_PREMISES_TENANTS` narrows the flag to the tenants it names; for
every other tenant the flag counts as off.

**Request v2.1 observations become inference premises.** With the flag on, the
observations of one field are qualified before inference. A qualified value may
be a rule input (a *premise*). It is never admitted: the field's own entry stays
`observed`, and section 3's never-admitted rule is unchanged. A value is a premise
only when all of the following hold:

- its `source_kind` is admitted by the property's `evidence_classes`, when the
  property declares them (see `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`);
- its stated `unit` equals the property's declared `unit` (no unit on both
  sides counts as equal; nothing is converted);
- no fact (request entity, provider or graph return) already names the field.

A field whose values disagree yields a premise only when one value supersedes
the others (11.2).

### 11.1 `derivation.input_sources`

| Key | Type | Meaning |
|---|---|---|
| `input_sources` | object: field name → array of string | Present on every `inferred` entry while the flag is on and the request carries observations. For each name in `inputs`, where that input came from. A premise lists its observations' `source_ref` values; a request value is `entity.<field>`; a provider or graph value is `pass:<n>/<source>`; a value derived in the same run is `rule:<rule_id>`. |

`method`, `rule_or_model_version` and `inputs` are unchanged, so lineage reads
as rule id, rule version, then each input's sources.

| Key | Type | Meaning |
|---|---|---|
| `confidence_basis` | string | Present on an `inferred` entry that rests on at least one premise (directly, or through a value derived from one in the same run), while the flag is on. `stated_premises`: every premise stated a confidence, and the entry's `confidence` is the minimum of the rule's and its inputs'. `unstated_premise`: some premise stated none, and the entry's `confidence` is `null`. |

A5: a premise whose observations stated no confidence has a `null` input
confidence. It is never read as 1.0, in the lineage or in the arithmetic. A
derivation resting on one reports `confidence: null`, never the rule's own
confidence. Inside the loop such a value counts as 0.0, so it never adds
readiness. A derived confidence never exceeds the rule's own or any stated
input confidence (section 4). With the flag off, or on a request without
observations, confidences are exactly as before.

### 11.2 `superseded` on an `observed` entry

| Key | Type | Meaning |
|---|---|---|
| `superseded` | object | Present when a field's observations disagree and one value is current: every observation of that value is strictly later (`observed_at`) than every observation of each other value. |
| `superseded.candidates` | array | The older values, each with `value`, `unit_status`, `unit` (when stated), `confidence` and `sources`. |
| `superseded.basis` | string | `observed_at`. |

The entry stays `observed`, with the current value and that value's sources only.
A superseded value is a stale statement, never a contradiction. Equal times, a
missing time or interleaved times leave the field `conflicting`, exactly as
section 3 states, with `resolution: null` and no premise.

### 11.3 `inadmissible_sources`

| Key | Type | Meaning |
|---|---|---|
| `inadmissible_sources` | array | Present on a field's entry when the property declares `evidence_classes` and some observations of it carry another `source_kind`. Each item is a `request_observation` source (`source_ref`, `method` = the `source_kind`, `independent: null`, `observed_at` when stated) plus `admissible: false` and the stated `value`. These sources are reported, never counted as the field's evidence. |

A field that has only inadmissible observations, and no other evidence, is
`unknown` with `unknown_reason: no_admissible_evidence`.

### 11.4 `convergence_reason: observation_premises_only`

A request that carries observations, while the flag is on, runs one inference pass
over its facts, its graph returns and its premises. It plans **no provider pass**,
and its `convergence_reason` is `observation_premises_only`.

## 12. Revision 3 (2026-12-23, additive)

The constant stays `eie.converge.response/v2`. Every state, `unknown_reason` and
refusal code is unchanged, and a consumer that ignores unknown members reads every
response exactly as before. The members appear only when the cartridge's `key_fields`
for the node include `name`. Then each provider reply is asked which company it found,
and that name and city are compared with the request's
(`app/engines/subject_check.py`; the comparison rules are `subject` in
`docs/contracts/agents/prompt-contracts/_index.yaml`).

### 12.1 `field_evidence[*].subject_check`

Optional string. Which company the replies behind this entry's value described.

| Value | Meaning |
|---|---|
| absent | Every reply behind the value named the requested company, no check ran, or no provider reply is behind the value. |
| `partial_match` | At least one named a company whose name only contains the requested one, or is contained in it, in the same stated city. |
| `unconfirmed` | At least one stated no company name, or the request carried none, and none was a partial match. |
| `mismatched` | Only replies about another company gave the field a value. The entry is `external_claim` or `conflicting`, and never admitted. |

It qualifies the evidence and decides nothing: `state`, `admitted` and `confidence`
keep their meaning. `partial_match` and `unconfirmed` may be admitted.

### 12.2 `field_evidence[*].mismatched_replies`

Optional non-empty array. What replies about another company said of the field. They
never vote, are never listed in `sources`, and do not change the entry's confidence.

| Key | Type | Meaning |
|---|---|---|
| `value` | any JSON value | The value that reply gave. |
| `confidence` | number in [0, 1] | The confidence that reply stated; 0 when it stated none. |
| `subject` | object | The `name` and `city` that reply stated, each present only when stated as text, cut to 256 characters. |

When every usable reply describes another company, the run is `failed`, its
`failure_reason` contains `subject_mismatch`, and its evidence is still listed.

## 13. Revision 4 (2026-12-23, clarification)

The constant stays `eie.converge.response/v2`, and no member, state or code is added.
Section 2 requires an entry for every name in `derivation.inputs`. This section says how
the entry of an input the request did not ask for is stated.

- **State.** It is that of the value the rule read: `observed` when the request supplied
  it, in its entity or as an observation used as a premise (section 11), `inferred` when
  another rule derived it (its own inputs then have entries too), and `external_claim` with
  a `graph` source when the graph returned it. A provider's value for a field the request
  did not ask for is dropped before any rule runs, so it is never an input.
- **Disagreement.** When the request supplied another value for the field, as an
  observation, the entry is `conflicting` with both values as candidates (section 3 rule 5),
  exactly as for a field the request asked for. The rule still read one of them;
  `derivation.input_sources` (section 11.1) names which, where it is present.
- **Admission.** It is always `admitted: false`: the request did not ask for it, so it is
  not in `fields` and is not an answer.
- **Proposals.** An input that would have no entry without this section is not listed in a
  proposal, which is about what was asked for. A field the request observed stays listed as
  before, and when its value is disputed `contains_conflict` is among the review reasons.

**Section 6 rule 1** says that entries for fields the request supplied but did not ask for
are always `observed`. Nothing changes for a field no derivation names. For an input this
section applies instead, because `observed` could hide a value the answer rests on.

A response that names an input without an entry is not valid. The producer fails it
(section 6).

## 14. Revision 5 (2026-12-25, additive)

The constant stays `eie.converge.response/v2`. Every state, `unknown_reason` and
refusal code is unchanged, and a consumer that ignores unknown members reads every
response exactly as before.

### 14.1 `field_evidence[*].disputed_properties`

A list whose declaration gives its elements optional number properties (for PlasticOS,
the melt flow and density bounds of a polymer line) is agreed on without them. Each
number is then voted on by itself among the replies that agreed. One that too few of
them state alike is left out of the element.

**A missing bound may be read as "no limit", which no reply said.** So the entry names
each number left out. The member is an optional non-empty array, present only on an
`external_claim` a provider pass produced:

| Key | Type | Meaning |
|---|---|---|
| `element` | object | The element as agreed, without its optional numbers. |
| `property` | string | The number left out. |
| `values` | array of number | Every value the agreeing replies stated for it. |

A consumer must not store or show the bound as open while it is named here. `state`,
`admitted` and `confidence` are those of the value without the disputed number.

An optional number a reply states in a form that is not a number ("0.3 g/10min", NaN,
true) is dropped before the vote, as if that reply had not stated it. Text and required
properties say what the element is: replies that differ there are `conflicting`, as before.

### 14.2 `convergence_reason: only_computed_fields_missing`

Every requested field a provider can answer is ready, and the rules did not derive the
rest. The run makes no further provider call. The missing fields stay `unknown` with
`no_evidence`.

## 15. Revision 6 (2027-01-01, additive)

The constant stays `eie.converge.response/v2`. Every other member is unchanged, and a
consumer that ignores unknown members reads every response exactly as before.

A response that is a failure also carries the top-level member **`status: "failed"`**. The
rule is that of converge v1 (`v1.md`, rule 2): `state` is `failed`, or it is `degraded` and
`fields` is empty. What `field_evidence` holds does not change that, because it then
carries no admitted value. On every other response the member is absent, never `null`. Its
only value is `failed`; `state` is never copied into it.

## 16. Revision 7 (2027-01-02, additive)

The constant stays `eie.converge.response/v2`, and no top-level member is added. When the
deadline cut a later pass or kept it from starting, a run that had found a requested value
is `completed` and carries it in `fields`, as in v1 (`v1.md`, rule 2).
`feature_vector.passes_cut_by_deadline` lists the numbers of those passes; one above
`pass_count` did not start. The key is absent when there was none. `convergence_reason` is
`deadline_exhausted` when the next pass was kept from starting. `feature_vector` is open: a
consumer ignores keys it does not know.

So `completed` does not say that every pass was made. A requested field that is `unknown`
with `no_evidence` beside `passes_cut_by_deadline` may only be one that was not asked for
again. A consumer that needs to know reads the key; with `max_passes: 1` there is no later
pass and the key never stands for one. A run that found nothing stays `degraded` with
empty `fields`.
