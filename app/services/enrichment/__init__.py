"""
Enrichment package.

Holds the vendor lookup adapters (``sources``: Clearbit, ZoomInfo, Apollo, Hunter)
that ``app/services/providers/lookup.py`` calls from the active enrichment owner,
``app/engines/enrichment_orchestrator.enrich_entity``.

The multi-source WaterfallEngine, its second consensus, uncertainty, quality scorer
and KB resolver were retired in P1 (lanes/P1_MULTI_PROVIDER.md): selection and
fallback live in the active owner, and the live consensus is
``app/services/consensus_engine``.
"""
