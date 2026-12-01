# Lane L10-b2 — extension keys: line items, pre-cut undeclared values, retention

- Implements: M-L10-GO D10-1 (capture), M-A2, M-L10B-SCOPE
  ([`../DECISIONS.md`](../DECISIONS.md)); CEG addendum A2
- Status: approved (M-L10B-SCOPE); mandatory. L10 is not reported done until
  this lane merges. Held until L10-b (#454) merges, because it extends the same
  functions
- C-13: touches `app/engines/handlers.py` and `app/engines/packet_router.py`;
  the PR names every other C-13 file and states it needs no change
- Merge method: squash, off `main`, not stacked

## Defect

The operator's requirement is that discovered and inferred fields reach the
graph. L10-b (#454) sends admitted undeclared values as A2 extension keys,
with three limits (recorded in [`L10-b-extension-capture.md`](L10-b-extension-capture.md),
*As built*):

1. Rows only: a line item never carries an extension key, although A2 captures
   undeclared keys "flat on the row and line items".
2. Values the request schema cuts are lost. `_run_canonical_converge` cuts the
   answer to the request schema before `converge_graph_fields`, and L10-a/L10-a2
   recover only fields the domain marks `graphonly: true`. So an undeclared
   admitted value reaches CEG only if the caller named it in the request schema.
3. When the extension history cannot be read, that run's admitted extension
   values are neither sent (correct, fail-closed) nor kept, so a later sync
   cannot send them. The L10-b spec says "no loss".

## Scope

1. **Line items.** Admitted undeclared scalar values on a line item are sent
   flat on that line item, on the same terms as rows: toggle ON, CEG support
   seen for the tenant, `enriched` only, never a declared property name, never
   observed, A2 bounds applied before sending (per line item: at most 32
   extension keys including companions, scalar, at most 4 KiB, EIE name rule).
   A line item outside the bounds sends its declared values and drops only the
   offending keys, with a log line. A line item never makes CEG refuse its row.
2. **Pre-cut capture.** With the effective toggle ON, admitted, non-null,
   scalar values of fields the domain does not declare are captured before the
   request-schema cut, on v1 and v2, the way L10-a2 captures graph-only fields,
   and reach `converge_graph_fields` as extension candidates. The answer is
   unchanged: a value the request-schema cut removed never appears in the v1 or
   v2 response, and an undeclared field the request schema names stays in the
   response exactly as today.
   Exclusions are the same as L10-a2 and L10-b: no observed value, no graph
   origin, no abstention or unadmitted evidence, nothing when the toggle is
   OFF.
3. **Retention when history is unreadable.** When the extension history read
   fails, the run still sends no extension key (L10-b's fail-closed rule
   stays). The admitted extension values are written to the durable
   graph-sync record as pending, so the next sync that can read the history
   sends them under the normal rules. The pending values are written in the
   same durable write as the run's graph-sync intent, never in a separate
   one. So if that write fails, the intent fails as a whole under the existing
   graph-sync failure rules, and no state exists where the intent is recorded
   but its extension values are lost.
4. Every path fails closed: nothing half-formed is sent, and CEG never
   receives a row or line item it would refuse whole.

## Exclusive write paths

- `app/engines/handlers.py` (`_run_canonical_converge` capture,
  `converge_graph_fields` candidates, `_pending_graph_extensions`)
- `app/engines/convergence_controller.py` (only to expose pre-cut admitted
  undeclared values, as L10-a2 does for graph-only fields; response unchanged)
- `app/engines/packet_router.py` (line-item projection)
- `app/services/pg_store.py` (pending retention)
- `tests/unit/test_extension_completeness.py`
- `docs/contracts/data/graph_sync_intents.md`, the *Extension keys*
  subsection: replace the three *As built* limits with the new behaviour
- `tests/contracts/tier2/test_extension_keys_contract.py`, adding the cases
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing tests first, one per scope item, through the real converge path:
  1. a line item's admitted undeclared value is not sent on `main`, and is
     sent on the branch;
  2. an undeclared value the request schema cut is not sent on `main`, and is
     sent on the branch, on both v1 and v2;
  3. with an unreadable history, the value is not pending on `main`, and is
     pending on the branch, then sent by the next readable sync.
- The v1 and v2 responses are byte-identical with and without the change,
  toggle ON and OFF.
- Toggle OFF: nothing sent. Observed rows and line items carry no extension
  keys.
- L10-b's and L10-a2's tests, and the audit tests of #456 and #458, pass
  unchanged.
- `make check` green; scoped pytest green against CEG `296082d69f7c` or later;
  CI green.

## Dependencies

L10-b (#454) merged.
