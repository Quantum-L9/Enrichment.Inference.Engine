# Answer to CEG: inbound graph-inference deduplication and `obligation_key` (2026-11-30)

Question (from the CEG CTO via the master): CEG proposes to reuse a stored
pending `obligation_key` when an evidence revision moves but the findings are
identical. How does EIE deduplicate, and is a stable key safe?

## How EIE deduplicates

- Producer key: `producer_key(packet)` is `packet.header.idempotency_key`, else
  `packet:<packet_id>` (`app/services/graph_return_channel.py:136-143`).
  Assumption, not verified in CEG: CEG's `obligation_key` arrives as that
  header key.
- Per-finding intake key: `sha256(producer_key | fact_key)`
  (`app/services/pg_store.py:1886-1889`), with
  `fact_key = sha256(tenant | entity | field | rule | value_digest)`
  (`pg_store.py:1878-1884`). Durable in table `graph_return_targets`, unique on
  `(tenant_id, intake_key)` (`pg_store.py:1848`), rows expire after 7 days
  (`GRAPH_RETURN_TTL_SECONDS`, `graph_return_channel.py:70`); in-process
  bounded `_seen` set (`graph_return_channel.py:302-303,406,437-440`).
- Fact level, independent of the producer key: `_unchanged_facts`
  (`pg_store.py:1957-1975`; the intake path dedupes on `intake_key` at
  `:2092-2100` and calls it at `:2106`) marks a finding `unchanged` when an accepted row
  with the same `fact_key` already holds at least that confidence.

## Answer

A key stable across an evidence-revision change is safe; nothing in EIE
assumes a new revision means a new key, and EIE never reads
`evidence_revision`. Caveat: if CEG reuses the key and the same fact returns
with higher confidence, the intake key is identical and EIE drops it as a
duplicate, losing the confidence increase. CEG's "identical findings" check
must include `confidence`. A different value changes `fact_key` and is kept.
