# Lane F17 — WaterfallEngine caller census (read-only)

- Implements: Q2, M-CTX-6 ([`../DECISIONS.md`](../DECISIONS.md))
- PR: none (read-only research, no change)
- Status: done 2026-11-30; result in [`../designs/f17-arch004.md`](../designs/f17-arch004.md)

## Objective

A complete caller census of `WaterfallEngine` on EIE `main`: every
definition, every caller with its path from a live entry point, and a
classification (live, test-only, script, dead), with file:line evidence and
Unknown where unproved.

## Exclusive write paths

None.

## Acceptance criteria

Census table plus classification, verified by the CTO against the code.
