# Request to l9-ci-core: narrow three routing rules for six EIE test sites

- Decision: SEMGREP-ROWS ([`../DECISIONS.md`](../DECISIONS.md)); carried
  upstream by the master
- Evidence only. EIE asks for no `nosemgrep`, path exclude, baseline or
  waiver, and makes no rename.
- Scan: the required Semgrep (`l9-ci`, Core `02f74d277f62`, profile
  `ci_fast`, nosem disabled, no waivers) over all 1056 in-scope files of EIE
  `main` `c0ac783`, re-run 2026-12-02. The rows below stand at the same lines
  on `main` `7702425f`.

Rule ids (provider prefix `l9.runtime.sdk.source.l9_ci.rulesets.semgrep.python.l9.routing.`):

| Canonical | Provider id |
|---|---|
| AST-ROUTING-002 | `gateclient-bypass-execute` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` |
| AST-ROUTING-004 | `httpx-direct-node-dispatch` |

## R1, R2 — `tests/e2e/gate_loop/driver/gate_loop_driver.py:180` (AST-ROUTING-002, AST-ROUTING-004)

- What the code does: `post()` sends a raw `httpx` POST to
  `{GATE_URL}/v1/execute`. The driver is test-only and runs inside the Gate
  image on the control network. It sends deliberately invalid packets
  (unsigned, corrupted signature, unknown or rogue key, HMAC downgrade,
  replay, expired deadline, raw dict wire) and records Gate's HTTP status for
  each. Positive flows already use the real `GateClient`.
- Why no honest code fix: `GateClient.send_to_gate` signs every packet, runs
  `_validate_outbound_transport` before sending and raises on non-2xx. It
  refuses to send exactly these packets and drops the status the test
  asserts. Any route around it weakens the negative test or calls SDK
  internals only to escape the rule.
- Proposed narrowing: do not report when the call sits under
  `tests/e2e/gate_loop/driver/**`, the receiver is a raw `httpx` client
  posting to Gate's own `/v1/execute`, and the result is used to assert Gate's
  refusal status.

## R3, R4, R5 — `tests/e2e/gate_loop/rail.py:1701`, `:1717`, `:1729` (AST-ROUTING-003)

- What the code does: `GRAPH_REG["internal_url"]` (`:1701`) and the rogue and
  hijack registrations (`:1717`, `:1729`) are bodies the test-only rail
  posts to Gate's admin register API to simulate an owner collision and a
  registration hijack, then restores and checks against the
  compose-declared value. They are registry test data, not dispatch targets.
- Why no honest code fix: reading the URLs from Gate's live registry would
  remove the check that Gate holds the compose-declared registration after
  restore; the test would get weaker (decided in SEMGREP-ROWS).
- Proposed narrowing: do not report when the URL is a value in a body sent to
  Gate's `/v1/admin/register` under `tests/e2e/gate_loop/**`, and the same
  case restores and checks that registration.

## R7 — `tests/services/test_gate_registration.py:141` (AST-ROUTING-003)

- What the code does: `_LEGACY_NODE_BODY.internal_url` is a frozen record of
  the registration body the deleted client sent and Gate accepted; the test
  compares the SDK's rendered body to it field by field.
- Why no honest code fix: deriving the record from code makes the
  `internal_url` check compare the code to itself.
- Proposed narrowing: do not report a URL in a module-level constant under
  `tests/` that is used only as an assertion comparand (the same class as the
  `:92` assert-comparand rule already narrowed in l9-ci-sdk#153).

## Not in this request

R6 (`tests/services/test_gate_registration.py:73`) is EIE's own self-URL fed to
`Settings`; it stays blocking in EIE (SEMGREP-ROWS) and is not offered for
narrowing.
