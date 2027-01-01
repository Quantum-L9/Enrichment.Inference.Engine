# Operator decisions consolidated: EIE `l9-ops` operationalization

Increment 5 (2026-12-31) closed everything closable within existing grants:
CEG pack 0.11.0 (PR #978) resolves withdrawal by declaration with all flags
still off; the executed-CI producer is qualified; the Topology publication
sidecar gap is closed in the Ops feed; the `test_gate_wiring` root cause is
fixed; live acceptance tests exist for all three surfaces and skip cleanly
without environment. This packet consolidates what remains — every item
below needs a named human or an operator act. Nothing here was performed.

## D1. Publish cartridge `l9-ops` 0.4.0 (Founder/CTO)

Bytes: `tests/fixtures/cartridges/l9-ops/spec.yaml`, sha256
`3988f3148c9644bdffc30fb5c22bd2a4eb95811c61d7a68a4dd3c63d3e9cc2bc`
(unchanged). Packet: `CARTRIDGE-REVIEW-0.4.0.md` (pack row now 0.11.0).

Needs: a **named human reviewer** approval comment (the comment URL is the
approval reference) and a **named consumer**. An agent cannot self-approve.

Prefilled publish command (from `docs/runbooks/native-domain-publication.md`),
after review:

```bash
.venv/bin/python -m scripts.domain_spec_operator publish \
  --root <store> --tenant "$L9_TENANT_ID" \
  --spec <materialized.yaml> \
  --reviewed-input-sha256 "$L9_REVIEWED_FINAL_SHA256" \
  --reviewed-by "$L9_NAMED_REVIEWER" \
  --approval-ref "$L9_APPROVAL_REFERENCE"
```

Release pairing (never split): `L9_OBSERVATION_PREMISES_ENABLED=true` **with**
`L9_OBSERVATION_PREMISES_TENANTS=l9-ops`. Enabling the first alone ends
PlasticOS research (#665).

## D2. Provision Gate reader `l9-ops-eie-reader` (Gate operator)

External operator act; no issuance command exists in-repo. Needed: Gate
policy records for prod key `l9-ops-eie-reader-v1` and staging
`l9-ops-eie-reader-staging-v1`, node `l9-ops-eie-reader`, tenant `l9-ops`,
action `converge` only; private key into Infisical project `l9-ops-mcp`
(prod/staging) as `L9_OPS_EIE_SIGNING_PRIVATE_KEY`. Routed as an issue in
Quantum-L9/L9-Ops-MCP. No key material travels in the issue.

## D3. Schedule the Topology producer (Topology lane / operator)

`tools/l9_ops_observation_requests.py` is a pure function of the three
lowered files and `--check` is byte-clean, but nothing runs it per Topology
publication. The Ops feed now copies the publication index sidecar into the
run artifact (Ops increment-5 PR), closing the input gap. Invocation point
and cadence remain an operator decision (delivery endpoint Unknown).

## D4. Enable two-writer flags (both engines' operators)

Declaration is in place (CEG pack 0.11.0); every flag stays off. Activation
order is enforced by CEG's own settings/boot check: precedence +
writer-scoped line delete together in CEG, joint-retraction/conflict-marker
flags in EIE. Also a reviewer decision: whether EIE's cartridge contract
adopts `line_provenance` into its row schema (today the sender refuses
withdrawals for `l9-ops` by construction).

## D5. Adopt an executed-CI cartridge field (Founder/reviewer)

`tools/l9_ops_executed_ci_observations.py` emits qualified
`l9.executed.ci` observations today. `l9-ops` 0.4.0 declares no CI field;
adopting one (e.g. `ci_witness_revision`, as the frozen predecessor did) is
a cartridge revision decision.

## D6. Ops release cut (existing release owner, platform)

PR #59 (HELD 0.8.0) already includes Ops #72 in its base; increment-5 Ops
changes land on `main` independently and ship with the owner's next cut.
Sequence #69 → #71 → #59 untouched. Routed as a comment on #59.

## D7. Tenant-scoped `value_from` (Founder)

Field-reference rules are proven behind a global off flag. Binding `l9-ops`
derivations to it needs a tenant-scoped decision analogous to #665.
