# L10 lanes held on CEG freezes or open questions

These lanes have a scope but are not dispatchable yet. Each becomes its own
spec file before dispatch.

| Lane | Objective | Blocked on |
|---|---|---|
| L10-b | now specified: [`L10-b-extension-capture.md`](L10-b-extension-capture.md) | L5-D2, L10-a, L10-e |
| L10-c | now specified: [`L10-c-confidence.md`](L10-c-confidence.md) | L5-D2 |
| L10-f | Record undeclared inference outputs as schema proposals, D10-4 | L10-a merged (shares `app/engines/handlers.py`, C-13) |
| L10-g | Readiness signal when the graph leg is on but `GATE_URL` is unset; default-on audit of every EIE↔CEG setting | Q-L10-1 (`observed_association_send_enabled`) |
| L10-h | PlasticOS domain revision declaring graph-only properties and their companions | L10-d merged; CEG pack mirror |
| NAMING | Rename `cartridge` identifiers to `domain` (e.g. `PLASTICOS_CARTRIDGE` in `app/engines/polymer_capability.py`, `resolve_cartridge_id` in `app/engines/domain_yaml_reader.py`, `_cartridge` / `cartridge_id` in `app/engines/converge_request_v2.py`, `_load_cartridge` in `app/engines/sweep_handlers.py`) | operator: listed as a finding only, not started |
