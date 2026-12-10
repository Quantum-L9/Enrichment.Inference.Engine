# Vendor lookup sources

`sources/` holds the vendor lookup adapters: Clearbit, ZoomInfo, Apollo and Hunter.
Each implements `BaseSource.enrich(domain, payload)`, never raises on a vendor
failure, and maps the vendor reply to canonical field names.

They are called from the active enrichment owner,
`app/engines/enrichment_orchestrator.enrich_entity`, through
`app/services/providers/lookup.py`. That happens only when the operator lists them
in `L9_ENRICHMENT_LOOKUP_PROVIDERS` and sets, for each one, its API key,
`L9_<VENDOR>_BASE_URL` and `L9_<VENDOR>_COST_USD_PER_CALL`. Without all three the
lookup is skipped with a recorded reason. A lookup reply votes in
`app/services/consensus_engine.py` with the operator's
`L9_LOOKUP_ASSERTED_CONFIDENCE`, or with no confidence (counted as 0).

LLM providers (Perplexity, OpenAI, Anthropic, DeepSeek) are not sources. They
answer the prompt through `app/services/providers/transport.py` (Perplexity
through `app/services/perplexity_client.py`).

History: P1 (2026-12-03, D14) retired the WaterfallEngine together with its second
consensus, uncertainty, quality scorer, KB resolver and the four source and
threshold YAML files. The reasons are in
`docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/P1_MULTI_PROVIDER.md`.
