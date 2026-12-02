# Lane ENRICH-SYNC-OPID — enrich-and-sync keeps the operation id and its declared shape

- Requested by: EIE CTO (CTO ASSIGN B3, 2026-12-02); spec only, not dispatched
- Merge method: squash, off `main`, not stacked

## Findings

1. **Operation id lost.** `enrich-and-sync`
   (`app/engines/orchestration_layer.py:74-93`, `handle_enrich_and_sync`)
   receives the transport `packet` but calls `handle_enrich(tenant, payload)`
   without it (`:82`). `handle_enrich` reads only `packet.header.packet_id`
   as the operation identity its side effects key on (D-7;
   `app/engines/handlers.py:777-809`, `_operation_id` at `:771-774`). Through
   `enrich-and-sync` that identity is `None`, so the D-7 operation id is lost
   for every side effect of the call.
2. **Undeclared key in the answer.** The same handler sets
   `enrich_result["side_effects"] = "coordinated"` (`:89`) on the returned
   dict. `side_effects` is not a member of `EnrichResponse`, whose published
   schema closes it (`docs/contracts/api/openapi.yaml:300`,
   `additionalProperties: false`, schema `EnrichResponse` from `:166`), and
   the tool schema declares the action returns `EnrichResponse`
   (`docs/contracts/agents/tool-schemas/enrich-contact.schema.json:46`,
   `x-returns`).

## Scope

- Pass the packet: `handle_enrich(tenant, payload, packet)`, so side effects
  key on the transport packet id exactly as a direct `enrich` call does.
- Decide what happens to `side_effects` with no contract violation. Two
  options, the lane records its choice:
  - (a) drop the key; the answer is then exactly `EnrichResponse`;
  - (b) keep the information but declare it: an optional member of
    `EnrichResponse` with the OpenAPI document and `x-returns` in lockstep,
    a public contract change that goes through VERSION / RELEASE-3-0-0.

## Exclusive paths

- `app/engines/orchestration_layer.py` (`_make_enrich_and_sync_handler` only)
- the tests that pin `enrich-and-sync`, named in the PR
- for option (b) only: `app/models/schemas.py` (`EnrichResponse`),
  `docs/contracts/api/openapi.yaml`, the tool schema, `CHANGELOG.md`

## Acceptance

- A test proves the operation id seen by the side effects equals
  `packet.header.packet_id` through `enrich-and-sync`, and fails on `main`.
- The answer validates against `EnrichResponse` as published (option a), or
  the published schema declares the member (option b), with the OpenAPI
  lockstep test green.
- C-13 lockstep checked (`orchestration_layer.py` is in the active transport
  bundle).
- CI green; independent audit PASS at the final head.
