# Acceptance matrix: exact proofs, negative cases and success measures

Every test requires a named target revision, test input/fixture, expected outcome, actual run receipt and statement of what was *not* proven. Prior to implementation, use current target-native test commands verified from the exact Makefiles/workflows; commands below are **outcomes**, not preauthorized shell commands.

## Phase 0 census and decision gates

| ID | Proof required |
|---|---|
| P00 | Rebind SHA for EIE, Gate, Odoo Staging, CEG and .github; identify deployed revisions separately. |
| P01 | List all Odoo/HubSpot/Salesforce adapter registrations and exactly which are reachable at runtime or only importable. |
| P02 | Show current Odoo `OdooClient` role is optional outbound XML-RPC writeback; prove or refute any actual inbound use. |
| P03 | Enumerate all Gate action owners, including manifest-derived ones, and show no unowned EIE CRM ingress action is assumed. |
| P04 | Read tenant source definitions, Odoo record and access rules; approve one source association type based on evidence. |
| P05 | Complete A vs B alternative decision: if A passes, B not built; if B chosen, show known-bad failing witness in A. |
| P06 | Shared-file conflict register vs Campaign II and Operational Acceptance, tied to PR exact heads and read/write owner. |

## Odoo provider/ingress tests

| ID | Proof required |
|---|---|
| O01 | Odoo is first provider, with no HubSpot/Salesforce account and zero HubSpot/Salesforce outbound calls. |
| O02 | All three EIE CRM registry keys remain functional; existing provider parity and HubSpot synthetic tests pass. |
| O03 | No Odoo addon -> EIE HTTP/SDK call exists; one Odoo Gate SDK import site remains; dynamic network test rejects direct EIE host. |
| O04 | Separate Odoo consumer and `odoo-plasticos-sync` identities obey Gate caller scopes. A consumer-signed `sync` is denied. |
| O05 | If new EIE inbound action needed, its Gate owner, caller policy, EIE advertisement and handler must be resolved *before* route testing; unknown action rejects. |
| O06 | Tenant/account/database/model identity prevents collisions from the same numeric Odoo record ID. |
| O07 | Missing/forbidden source relation, missing permissions, malformed data and remote failure never yield a fabricated association. |
| O08 | A source producer must not cause Odoo partner/company/lead writes, schema mutation or background fanout. |
| O09 | Existing Odoo `converge`, sweep, read-only review and writeback-allowlist contracts remain unchanged. |
| O10 | No additional XML-RPC provider credentials, new Gate client or direct Odoo-to-CEG/EIE socket are required for Odoo source ingress. |

## Observed relationship integrity and graph outcome

| ID | Proof required |
|---|---|
| R01 | Tenant spec resolves exactly one approved `observedfrom` and source/target `refnamespace`; no caller-chosen graph relation label. |
| R02 | No mapping or ambiguous/reversed mapping refuses before any network Graph call. |
| R03 | A source-confirmed relationship has deterministic, tenant/account/provider-scoped evidence ref and source ref. |
| R04 | The same association replayed twice creates one logical graph relation; idempotency and retries stable. |
| R05 | Two tenants with identical Odoo record IDs remain isolated, including graph identity and Gate policy. |
| R06 | Missing endpoint node, CEG negative ack, malformed ack or worker failure packet never reported as SYNCED. |
| R07 | Gate timeout vs Gate 4xx vs source authorization failure preserve distinct outcomes; unknown commit remains indeterminate. |
| R08 | EIE mirror-only mapped result is never called CEG-verified until CEG actually checked and acknowledged observedfrom. |
| R09 | `confidence=1.0` means association membership only, not interest, sales readiness, material suitability or revenue. |
| R10 | Source deletion/invalidation is not inferred from a missing partial query; explicitly document lifecycle proof or mark unresolved. |
| R11 | A real Gate-routed disposable Odoo source -> graph edge -> subsequent graph query/score consumer witness succeeds. |
| R12 | CEG scoring relevance requires tenant `reviewed`/`production` stage; unreviewed spec cannot make association scoreable. |

## Deferral and regression tests

| ID | Proof required |
|---|---|
| X01 | No runtime path, feature flag default, API, schema or new test added for N-ary inference. |
| X02 | No runtime path, feature flag default, API, schema or new test added for hierarchical synthesis. |
| X03 | HubSpot/Salesforce adapter behavior is preserved and no live external account setup is required. |
| X04 | Operational Acceptance pinned EIE/Gate/CEG/Odoo evidence remains valid or is explicitly requalified if shared code changes. |
| X05 | Campaign II overlapping symbols are merged/rebased in a controlled dependency order, not concurrently overwritten. |
| X06 | No paid API calls or production CRM mutations performed without separate explicit authorization. |

## Measurable outcomes

Minimum acceptable: >=1 *approved, source-verified* Odoo association accepted through Gate and represented as the *intended, directed* CEG edge with a durable acknowledgement; >=1 consuming graph query/scoring path demonstrating availability of that edge; 0 direct EIE calls; 0 unauthorized CRM mutations; 0 cross-tenant leakage; 0 false `SYNCED` on negative cases; duplicate replay creates 0 additional logical edges.

Quantify also: candidate associations enumerated; eligible vs refused; mapping-missing count; accepted/denied Gateway packets; graph-ack rate; replay duplicates; graph query/score difference between edge-absent baseline and edge-present candidate; latency/call count; any provider/network cost; code delta/added components. No numeric performance uplift is forecast without measurement.

A synthetic pass proves machinery only. A real operational pilot with source permissions and governed tenant semantics must be measured separately before calling the capability activated in production.
