"""
Core enrichment orchestrator — the pipeline.

Sequence:
  1. Check idempotency cache
  2. Parse target schema
  3. Resolve KB fragments (supplementary, never a gate)
  4. Compute uncertainty → adaptive variation budget
  5. Build prompt (schema-aware, entity-rich)
  6. Fire N async Sonar variations (bounded by semaphore)
  7. Validate each response (partial acceptance)
  8. Weighted consensus synthesis
  9. Assemble response with full provenance
  10. Cache idempotency key
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any

import structlog

from ..core.config import Settings
from ..core.sonar_clamp import clamp_from, effective_model
from ..engines.convergence.field_evidence import withheld_fields
from ..engines.spec_types import optional_numbers
from ..engines.subject_check import (
    MISMATCHED,
    SUBJECT_MISMATCH,
    ExpectedSubject,
    check_subject,
    subject_notes,
)
from ..models.schemas import (
    DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    EnrichRequest,
    EnrichResponse,
)
from ..services.circuit_breaker import CircuitBreaker
from ..services.consensus_engine import (
    apply_field_confidence_thresholds,
    apply_field_score_thresholds,
    synthesize,
)
from ..services.deterministic_provider import PROVIDER_NAME as DETERMINISTIC_PROVIDER
from ..services.deterministic_provider import query_deterministic
from ..services.idempotency import (
    IdempotencyConflictError,
    IdempotencyStore,
    request_fingerprint,
)
from ..services.perplexity_client import (
    RequestDeadlineError,
    SonarResponse,
    query_perplexity,
)
from ..services.prompt_builder import build_prompt, build_schema_hash, shown_to_provider
from ..services.providers.catalog import (
    PERPLEXITY,
    provider_model,
    selected_llm_providers,
    unconfigured_reason,
)
from ..services.providers.lookup import query_lookup
from ..services.providers.spend import RequestCounter, counting_requests, record_spend
from ..services.providers.transport import query_llm
from ..services.request_deadline import (
    current_deadline,
    further_call_scope,
    provider_attempt_timeout,
)
from ..services.uncertainty_engine import compute_uncertainty
from ..services.validation_engine import ValidationError, validate_response
from ..utils.safe_convert import normalize_confidence

logger = structlog.get_logger("orchestrator")

# Starts every failure_reason of a run the request deadline stopped.
REQUEST_DEADLINE_EXHAUSTED = "request_deadline_exhausted"
# feature_vector key: how many provider calls the deadline cut or never let start.
DEADLINE_CUT_CALLS = "deadline_cut_calls"
# failure_reason when the count owner authorized no provider variation.
NO_VARIATIONS_AUTHORIZED = "no_variations_authorized"

# CB_FAILURE_THRESHOLD / CB_COOLDOWN_SECONDS (F-023). Settings() rather than the
# cached get_settings(): building the breaker at import must not freeze the
# process-wide settings cache before tests or the app configure the environment.
breaker = CircuitBreaker.from_settings(Settings())


def _conflict_response(exc: IdempotencyConflictError, start: float) -> EnrichResponse:
    return EnrichResponse(
        state="failed",
        failure_reason=f"idempotency_key_conflict: {exc}",
        processing_time_ms=int((time.monotonic() - start) * 1000),
    )


def _replay_binding(
    request: EnrichRequest,
    idem_store: IdempotencyStore | None,
    idempotency_scope: str | None,
) -> tuple[IdempotencyStore, str, str, str] | None:
    """(store, scope, key, fingerprint) when this request takes part in replay.

    A caller key with no authenticated scope is not cached at all (EIE-FIX-001):
    caching it would put it back in a namespace every caller shares.
    """
    if not request.idempotency_key or idem_store is None:
        return None
    if idempotency_scope is None:
        logger.warning("idempotency_unscoped_bypass")
        return None
    fingerprint = request_fingerprint(request.model_dump(mode="json", exclude={"idempotency_key"}))
    return idem_store, idempotency_scope, request.idempotency_key, fingerprint


async def enrich_entity(
    request: EnrichRequest,
    settings: Settings,
    kb_resolver,
    idem_store: IdempotencyStore | None = None,
    sonar_config=None,
    *,
    idempotency_scope: str | None = None,
    authorized_variations: int | None = None,
    report_withheld: bool = False,
    expected_subject: ExpectedSubject | None = None,
    min_confidence: float | None = None,
    stop_when_partial: bool = False,
    provider_returned: Mapping[str, Any] | None = None,
) -> EnrichResponse:
    """Full enrichment pipeline for a single entity.

    `report_withheld` adds `feature_vector["withheld_fields"]`: what valid
    replies said about fields this pass did not admit. The convergence loop
    asks for it only to answer in response v2; without it the response shape
    is exactly what it was.

    Parameters
    ----------
    sonar_config : SonarConfig | None
        When provided by the convergence controller, overrides default model,
        search_context_size, domain_filter, max_tokens, temperature, and
        variation count. This enables right-sized API calls per pass.
    idempotency_scope : str | None
        The authenticated identity that owns `request.idempotency_key`
        (app.services.idempotency.tenant_scope / api_key_scope). Without it
        the key is not replayed or recorded.
    authorized_variations : int | None
        The convergence loop's D-9 v2 pass budget. When given it is the
        target variation count; neither the optimizer's recommendation nor
        the single-pass heuristic re-decides it. Direct enrich omits it and
        keeps ``compute_uncertainty`` as the count owner.
    expected_subject : ExpectedSubject | None
        The company the convergence loop's request is about. When given, each
        reply is asked which company it found, and one that names another
        never votes (subject_check). None asks and checks nothing.
    min_confidence : float | None
        The cartridge's declared minimum. A reply that states less, or states
        none, never votes; it stays evidence. None applies no minimum.
    stop_when_partial : bool
        A later pass will ask again for what is missing, so a confident first
        reply that gives most of the fields ends this one.
    provider_returned : Mapping[str, Any] | None
        What providers returned earlier in this converge run. When given, even
        empty, a provider is shown only the entity's identity facts and these
        values (``shown_to_provider``). None (direct enrich) shows the entity.
    """
    start = time.monotonic()

    replay = _replay_binding(request, idem_store, idempotency_scope)
    if replay is not None:
        store, scope, key, fingerprint = replay
        try:
            cached = await store.get(scope, key, fingerprint)
        except IdempotencyConflictError as exc:
            return _conflict_response(exc, start)
        if cached:
            return EnrichResponse(**cached)

    # If sonar_config says all fields are inferrable, skip the API call entirely
    if sonar_config and sonar_config.disable_search:
        elapsed = int((time.monotonic() - start) * 1000)
        logger.info(
            "pipeline_skipped_inferrable",
            reason=sonar_config.resolution_reason,
        )
        return EnrichResponse(
            fields={},
            confidence=0.0,
            variation_count=0,
            uncertainty_score=0.0,
            pass_count=1,
            inference_version="v2.2.0",
            processing_time_ms=elapsed,
            tokens_used=0,
            state="completed",
        )

    try:
        target_schema = request.schema_
        shown = (
            request.entity
            if provider_returned is None
            else shown_to_provider(request.entity, provider_returned)
        )

        kb_data = kb_resolver.resolve(
            kb_context=request.kb_context,
            # The fragments this selects are part of the question.
            entity=shown,
            max_fragments=3,
        )

        # One target owner per path (post-#320 F2): the convergence planner
        # when it authorized a count, else a resolved SonarConfig, else the
        # single-pass heuristic. A zero from either owner is a real zero, never
        # a cue to fall back to the heuristic. The hard caps are mechanical:
        # request.max_variations (the caller's cap, and in the loop also the
        # pass budget) and the resolved config's count.
        if authorized_variations is not None:
            target = authorized_variations
        elif sonar_config is not None:
            target = sonar_config.variations
        else:
            target = compute_uncertainty(
                entity=request.entity,
                target_schema=target_schema,
                max_variations=request.max_variations,
            )
        variation_count = max(min(target, request.max_variations), 0)
        if sonar_config is not None:
            variation_count = min(variation_count, sonar_config.variations)
        if variation_count == 0:
            elapsed = int((time.monotonic() - start) * 1000)
            logger.info("pipeline_skipped_no_variations_authorized", elapsed_ms=elapsed)
            return EnrichResponse(
                state="failed",
                failure_reason=NO_VARIATIONS_AUTHORIZED,
                variation_count=0,
                consensus_threshold=request.consensus_threshold,
                uncertainty_score=0.0,
                pass_count=1,
                kb_content_hash=kb_data["content_hash"],
                kb_fragment_ids=kb_data["fragment_ids"],
                kb_files_consulted=kb_data["kb_files"],
                tokens_used=0,
                processing_time_ms=elapsed,
            )

        # Determine model — sonar_config overrides settings default
        model = sonar_config.model.value if sonar_config else settings.perplexity_model
        # D11: log and build the prompt for the model the clamp will actually send.
        model = effective_model(model, clamp_from(settings))
        # The model a Perplexity call sends, whether Perplexity is the primary or
        # a fallback behind another provider.
        sonar_model = model
        primary = selected_llm_providers(settings)[0]
        if settings.l9_enrichment_provider != DETERMINISTIC_PROVIDER and primary != PERPLEXITY:
            # P1: the prompt is the same; the model sent is the provider's own,
            # under the operator's generic clamp (app/services/providers).
            model = provider_model(primary, settings)

        logger.info(
            "pipeline_started",
            entity_name=shown.get("Name", shown.get("name", "?")),
            object_type=request.object_type,
            variations=variation_count,
            kb_fragments=len(kb_data["fragment_ids"]),
            sonar_optimized=sonar_config is not None,
            model=model,
        )

        payload = build_prompt(
            entity=shown,
            object_type=request.object_type,
            objective=request.objective,
            target_schema=target_schema,
            kb_context_text=kb_data["context_text"],
            model=model,
            sonar_config=sonar_config,
            ask_subject=expected_subject is not None,
        )

        # If sonar_config provides API params, merge them into the payload
        if sonar_config:
            api_params = sonar_config.to_api_params()
            # Overlay sonar_config params onto the payload (model, temperature, max_tokens, etc.)
            payload["model"] = api_params.get("model", payload.get("model"))
            payload["temperature"] = api_params.get("temperature", payload.get("temperature"))
            payload["max_tokens"] = api_params.get("max_tokens", payload.get("max_tokens"))
            if "web_search_options" in api_params:
                payload["web_search_options"] = api_params["web_search_options"]
            if "search_recency_filter" in api_params:
                payload["search_recency_filter"] = api_params["search_recency_filter"]
            if "search_domain_filter" in api_params:
                payload["search_domain_filter"] = api_params["search_domain_filter"]
            if "response_format" in api_params:
                payload["response_format"] = api_params["response_format"]
            if "search_mode" in api_params:
                payload["search_mode"] = api_params["search_mode"]
            if api_params.get("disable_search"):
                payload["disable_search"] = True

        # E4/E5: one attempt's transport timeout comes out of what is left of
        # the shared request deadline, never from a fixed per-attempt constant.
        effective_timeout = provider_attempt_timeout(float(settings.default_timeout_seconds))
        if effective_timeout is None:
            elapsed = int((time.monotonic() - start) * 1000)
            logger.warning(
                "pipeline_skipped_deadline",
                reason="remaining request budget below response reserve",
                elapsed_ms=elapsed,
            )
            return EnrichResponse(
                state="failed",
                failure_reason=f"{REQUEST_DEADLINE_EXHAUSTED}_before_provider_call",
                variation_count=0,
                consensus_threshold=request.consensus_threshold,
                uncertainty_score=0.0,
                pass_count=1,
                kb_content_hash=kb_data["content_hash"],
                kb_fragment_ids=kb_data["fragment_ids"],
                kb_files_consulted=kb_data["kb_files"],
                tokens_used=0,
                processing_time_ms=elapsed,
            )

        logger.info(
            "provider_timeout_resolved",
            effective_timeout_s=round(effective_timeout, 3),
            deadline_bound=current_deadline() is not None,
        )

        sem = asyncio.Semaphore(settings.max_concurrent_variations)
        # P1: requests sent per provider (C-K1). Each transport counts every
        # request it sends, EIE's own retries included, so this equals the
        # provider's request count; a call that sent nothing (open circuit,
        # deadline, unconfigured) counts nothing.
        requests_sent = RequestCounter()
        provider_calls = requests_sent.counts

        # EIE-009: the source is a configuration choice, never a fallback. The
        # deterministic source computes the answer from the entity and the target
        # schema, so `enrich` reaches state="completed" — and therefore
        # _persist_and_sync, and therefore the Gate -> CEG leg — with no provider
        # egress. A missing key or an open circuit still fails; nothing selects
        # this implicitly.
        if settings.l9_enrichment_provider == DETERMINISTIC_PROVIDER:

            async def _call() -> SonarResponse:
                return await query_deterministic(
                    entity=request.entity,
                    target_schema=target_schema,
                )

        else:
            chain = _callable_chain(settings)

            async def _one_provider(name: str) -> SonarResponse:
                with counting_requests(requests_sent):
                    if name == PERPLEXITY:
                        # A payload built for another primary names that provider's
                        # model; a Perplexity fallback must send a Sonar model.
                        sonar_payload = (
                            payload
                            if payload.get("model") == sonar_model
                            else {**payload, "model": sonar_model}
                        )
                        return await query_perplexity(
                            payload=sonar_payload,
                            api_key=settings.perplexity_api_key,
                            breaker=breaker,
                            timeout=effective_timeout,
                        )
                    return await query_llm(name, payload, settings, timeout=effective_timeout)

            async def _call() -> SonarResponse:
                async with sem:
                    return await _with_fallback(chain, _one_provider)

        results = await _collect_variations(
            call=_call,
            variation_count=variation_count,
            target_schema=target_schema,
            threshold=request.consensus_threshold,
            field_thresholds=request.field_thresholds,
            default_field_threshold=DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
            expected_subject=expected_subject,
            min_confidence=min_confidence,
            stop_when_partial=stop_when_partial,
        )
        calls_made = len(results)

        # P1: each configured lookup answers once and votes like a variation.
        if settings.l9_enrichment_provider != DETERMINISTIC_PROVIDER:
            # The variations may have spent most of the request budget: lookups
            # take what is left now, and none starts without room for an attempt.
            lookup_timeout = provider_attempt_timeout(float(settings.default_timeout_seconds))
            results = results + await _collect_lookups(
                request, shown, target_schema, settings, lookup_timeout, requests_sent
            )

        cut_calls = _deadline_cut_calls(results)
        cut_prefix = f"{REQUEST_DEADLINE_EXHAUSTED}: " if cut_calls else ""
        voting, off_subject = _split_by_subject(results, expected_subject)
        valid, raw_payloads, errors, total_tokens = _process_variation_results(
            voting, target_schema
        )
        off_replies, off_raw, _, off_tokens = _process_variation_results(off_subject, target_schema)
        raw_payloads += off_raw
        total_tokens += off_tokens
        if off_subject:
            logger.warning(
                SUBJECT_MISMATCH,
                mismatched=len(off_subject),
                replies=len(results),
                stated=[raw["subject"] for raw in off_raw],
            )
        notes = (
            _subject_notes(
                voting,
                zip(off_raw, off_replies, strict=True),
                expected_subject,
                target_schema,
                min_confidence,
            )
            if report_withheld and expected_subject is not None
            else None
        )
        priced_tokens, provider_cost = _priced_spend(results)

        elapsed = int((time.monotonic() - start) * 1000)

        if not valid:
            return _costed(
                EnrichResponse(
                    state="failed",
                    failure_reason=(
                        f"{SUBJECT_MISMATCH}: every usable reply ({len(off_subject)} of "
                        f"{len(results)}) does not match the requested name and city"
                        if off_subject
                        else cut_prefix
                        + f"no_valid_responses ({len(errors)} errors: {'; '.join(errors[:3])})"
                    ),
                    feature_vector=None
                    if notes is None
                    else {
                        "withheld_fields": withheld_fields(off_replies, (), target_schema or {}),
                        "subject_notes": notes,
                    },
                    enrichment_payload={"raw": raw_payloads},
                    variation_count=calls_made,
                    consensus_threshold=request.consensus_threshold,
                    uncertainty_score=0.0,  # Single-pass mode has no uncertainty tracking
                    pass_count=1,
                    kb_content_hash=kb_data["content_hash"],
                    kb_fragment_ids=kb_data["fragment_ids"],
                    kb_files_consulted=kb_data["kb_files"],
                    tokens_used=total_tokens,
                    processing_time_ms=elapsed,
                ),
                priced_tokens,
                provider_cost,
                provider_calls,
            )

        # Timeouts are not dissenting votes. Agreement is measured across
        # replies that actually came back, so one good `street` is not
        # discarded because the sibling call never answered.
        # A consumer map may be partial: a requested field it omits is held to
        # the default field confidence threshold, never to consensus_threshold.
        # An empty map on a schema-free request names no field and stays a no-op.
        field_bars = request.field_thresholds is not None and bool(
            target_schema or request.field_thresholds
        )
        # Every valid reply, before any bar removes a value: what a withheld
        # field's evidence is read from (response v2).
        replies = valid
        if min_confidence is not None:
            # Judged on what the reply states, not on the final score: one
            # dissenting reply caps that at 0.5.
            valid = [r for r in replies if _is_confident(r, min_confidence)]
            if len(valid) < len(replies):
                logger.info(
                    "replies_below_min_confidence",
                    dropped=len(replies) - len(valid),
                    replies=len(replies),
                    min_confidence=min_confidence,
                )
        if field_bars and request.field_thresholds is not None:
            valid = apply_field_confidence_thresholds(
                valid,
                request.field_thresholds,
                requested_fields=target_schema or {},
                default_threshold=DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
            )
        synthesis = synthesize(
            valid,
            request.consensus_threshold,
            total_attempted=len(valid),
            optional_numbers={
                name: optional_numbers(declared) for name, declared in (target_schema or {}).items()
            },
        )
        # The bar applies to the score the response carries as well, so dissent
        # or a synthetic median never delivers a field below it (post-#320 F1).
        if field_bars and request.field_thresholds is not None:
            synthesis = apply_field_score_thresholds(
                synthesis,
                request.field_thresholds,
                requested_fields=target_schema or {},
                default_threshold=DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
            )

        withheld: dict[str, Any] | None = (
            withheld_fields(replies, synthesis["fields"], target_schema or {})
            if report_withheld
            else None
        )
        if withheld is not None:
            # A reply about another company is evidence only where no other reply spoke.
            spoken = {*synthesis["fields"], *withheld}
            withheld.update(withheld_fields(off_replies, spoken, target_schema or {}))
        evidence_notes = {
            **({} if withheld is None else {"withheld_fields": withheld}),
            **({} if notes is None else {"subject_notes": notes}),
            **({DEADLINE_CUT_CALLS: cut_calls} if cut_calls else {}),
        }
        disputed = {
            name: record
            for name, record in synthesis.get("disputed_properties", {}).items()
            if name in synthesis["fields"]
        }
        if disputed:
            evidence_notes["disputed_properties"] = disputed

        if not synthesis["fields"]:
            return _costed(
                EnrichResponse(
                    state="failed",
                    failure_reason="no_fields_above_consensus_threshold",
                    feature_vector=evidence_notes or None,
                    confidence=synthesis["confidence"],
                    variation_count=calls_made,
                    consensus_threshold=request.consensus_threshold,
                    uncertainty_score=0.0,  # Single-pass mode has no uncertainty tracking
                    pass_count=1,
                    kb_content_hash=kb_data["content_hash"],
                    kb_fragment_ids=kb_data["fragment_ids"],
                    kb_files_consulted=kb_data["kb_files"],
                    enrichment_payload={"raw": raw_payloads},
                    tokens_used=total_tokens,
                    processing_time_ms=elapsed,
                ),
                priced_tokens,
                provider_cost,
                provider_calls,
            )

        schema_hash = build_schema_hash(target_schema)

        # NEW: Extract per-field confidence from synthesis
        per_field_confidence = synthesis.get("per_field_confidence", {})

        resp = EnrichResponse(
            fields=synthesis["fields"],
            confidence=round(synthesis["confidence"], 4),
            kb_content_hash=kb_data["content_hash"],
            kb_fragment_ids=kb_data["fragment_ids"],
            kb_files_consulted=kb_data["kb_files"],
            variation_count=calls_made,
            consensus_threshold=request.consensus_threshold,
            uncertainty_score=0.0,  # Single-pass mode has no uncertainty tracking
            pass_count=1,
            inference_version="v2.2.0",
            processing_time_ms=elapsed,
            tokens_used=total_tokens,
            enrichment_payload={"raw": raw_payloads},
            feature_vector={
                "schema_hash": schema_hash,
                "fields_enriched": list(synthesis["fields"].keys()),
                "per_field_confidence": per_field_confidence,  # NEW
                "requested_fields": sorted(request.schema_ or {}),
                **evidence_notes,
            },
            state="completed",
        )
        _costed(resp, priced_tokens, provider_cost, provider_calls)

        if replay is not None:
            store, scope, key, fingerprint = replay
            # A duplicate that was in flight alongside this one may have bound
            # the key first. Answer with what the key holds, never with a result
            # a later retry would contradict.
            try:
                bound = await store.set(scope, key, fingerprint, resp.model_dump())
            except IdempotencyConflictError as exc:
                return _conflict_response(exc, start)
            if bound is not None:
                # The key was bound first by an in-flight duplicate; this call's
                # spend is still this call's.
                resp = _costed(
                    EnrichResponse(**bound), priced_tokens, provider_cost, provider_calls
                )

        logger.info(
            "pipeline_completed",
            provider_calls=provider_calls,
            provider_cost_usd=round(provider_cost, 6),
            fields_enriched=len(synthesis["fields"]),
            confidence=resp.confidence,
            tokens=total_tokens,
            elapsed_ms=elapsed,
        )

        return resp

    except Exception as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        logger.error("pipeline_fatal", error=str(exc), exc_info=True)
        return EnrichResponse(
            state="failed",
            failure_reason=str(exc),
            processing_time_ms=elapsed,
        )


# ── P1: provider selection, fallback, lookups, cost ──────────────────────────


def _callable_chain(settings: Settings) -> list[str]:
    """The primary, then each fallback, in operator order, configured ones only.

    A P1 provider with no key is skipped and the reason recorded; it never sends
    a request with an empty credential. With no provider left the chain is
    empty, so the call fails (``_with_fallback``), as a missing key always has
    (EIE-009); it is never answered by another source.

    A Perplexity primary is still always called, as before P1: its keyless
    behavior is unchanged here (lanes/P1_MULTI_PROVIDER.md, residuals).
    """
    callable_chain = []
    for index, name in enumerate(selected_llm_providers(settings)):
        reason = unconfigured_reason(name, settings)
        if reason is None or (index == 0 and name == PERPLEXITY):
            callable_chain.append(name)
        else:
            role = "primary" if index == 0 else "fallback"
            logger.info("provider_skipped", provider=name, role=role, reason=reason)
    return callable_chain


async def _with_fallback(
    chain: list[str], call_one: Callable[[str], Awaitable[SonarResponse]]
) -> SonarResponse:
    """Call the chain in order until one provider answers.

    A provider that answered (even with a reply that is not JSON) ends the
    chain: a bad answer is a failed variation, not an outage. Only a call that
    produced no answer (transport error, retryable status after EIE's retries,
    open circuit, deadline) moves to the next provider. Each next call still
    runs under the shared request deadline, which its transport enforces.
    """
    last: BaseException | None = None
    for index, name in enumerate(chain):
        try:
            if index == 0:
                return await call_one(name)
            with further_call_scope():
                return await call_one(name)
        except Exception as exc:
            last = exc
            if index + 1 < len(chain):
                logger.warning(
                    "provider_fallback",
                    failed=name,
                    next=chain[index + 1],
                    error_type=type(exc).__name__,
                )
                continue
            raise
    raise RuntimeError("no provider in the chain") from last


async def _collect_lookups(
    request: EnrichRequest,
    shown: Mapping[str, Any],
    target_schema: Any,
    settings: Settings,
    timeout: float | None,
    requests_sent: RequestCounter,
) -> list[Any]:
    """One reply from each configured lookup; unconfigured ones are skipped.

    `timeout` None means the shared request deadline leaves no room for an
    attempt: none is started. `enrich` and `discover` count each as a cut call.
    """
    names = []
    for name in settings.l9_enrichment_lookup_providers:
        reason = unconfigured_reason(name, settings)
        if reason is None:
            names.append(name)
        else:
            logger.info("provider_skipped", provider=name, role="lookup", reason=reason)
    if not names:
        return []
    if timeout is None:
        for name in names:
            logger.info("provider_skipped", provider=name, role="lookup", reason="deadline")
        if not _whole_time_run():
            return []
        return [RequestDeadlineError(f"{name}: lookup not started, no time left") for name in names]
    # C-K1: each adapter counts the requests it sends; a lookup that sends
    # nothing (no adapter domain, no identifier) counts nothing.
    with counting_requests(requests_sent):
        replies = await asyncio.gather(
            *[
                query_lookup(
                    name,
                    entity=shown,
                    object_type=request.object_type,
                    target_schema=target_schema,
                    settings=settings,
                    timeout=timeout,
                )
                for name in names
            ],
            return_exceptions=True,
        )
    return [r for r in replies if r is not None]


def _whole_time_run() -> bool:
    """Whether this is one `enrich` or `discover` run with a deadline."""
    deadline = current_deadline()
    return deadline is not None and deadline.whole_time


def _deadline_cut_calls(results: list[Any]) -> int:
    """Calls the deadline of an `enrich` or `discover` run cut or never let start.

    EIE raises a `TimeoutError` for each: `RequestDeadlineError`, or a plain one
    where the provider's own failure counts too. A provider's error is not one.
    0 in `converge`, which names its deadline stop itself, and without a deadline.
    """
    if not _whole_time_run():
        return 0
    return sum(1 for result in results if isinstance(result, TimeoutError))


def _priced_spend(results: list[Any]) -> tuple[int, float]:
    """(tokens, USD) spent at non-Perplexity providers, at list price."""
    tokens = 0
    cost = 0.0
    for result in results:
        if isinstance(result, SonarResponse) and result.provider != PERPLEXITY:
            tokens += result.tokens_used
            cost += result.cost_usd or 0.0
    return tokens, cost


def _costed(
    response: EnrichResponse, priced_tokens: int, cost: float, calls: dict[str, int]
) -> EnrichResponse:
    """Record this call's provider spend in the caller's scope; return the response."""
    record_spend(priced_tokens, cost, calls)
    return response


def _split_by_subject(
    results: list[Any], expected: ExpectedSubject | None
) -> tuple[list[Any], list[Any]]:
    """(results that vote, replies that describe another company), each in reply order."""
    voting: list[Any] = []
    off_subject: list[Any] = []
    for result in results:
        off = expected is not None and _names_another(result, expected)
        (off_subject if off else voting).append(result)
    return voting, off_subject


def _names_another(result: Any, expected: ExpectedSubject) -> bool:
    return isinstance(result, SonarResponse) and check_subject(expected, result.data) == MISMATCHED


def _is_confident(reply: Mapping[str, Any], min_confidence: float | None) -> bool:
    return min_confidence is None or normalize_confidence(reply.get("confidence")) >= min_confidence


def _subject_notes(
    voting: list[Any],
    off_subject: Iterable[tuple[Any, dict[str, Any]]],
    expected: ExpectedSubject,
    target_schema: Any,
    min_confidence: float | None,
) -> dict[str, dict[str, Any]]:
    """What the subject check found, per field (response v2 evidence).

    A reply below the minimum confidence speaks only for a field no vote gave.
    """
    checked = [
        (check_subject(expected, result.data), validate_response(result.data, target_schema))
        for result in voting
        if isinstance(result, SonarResponse) and isinstance(result.data, dict)
    ]
    voted = {name for _, r in checked if _is_confident(r, min_confidence) for name in r}
    return subject_notes(
        [
            (check, r)
            if _is_confident(r, min_confidence)
            else (check, {name: value for name, value in r.items() if name not in voted})
            for check, r in checked
        ],
        off_subject,
    )


_RESPONSE_METADATA = frozenset(
    {"confidence", "subject", "reasoning", "sources", "citations", "explanation"}
)


def _has_non_metadata_field(validated: dict[str, Any]) -> bool:
    """True when the normalized reply carries a usable enriched value."""
    for name, value in validated.items():
        if name in _RESPONSE_METADATA:
            continue
        if value in (None, "", [], {}):
            continue
        return True
    return False


def _reply_is_sufficient(
    result: Any,
    target_schema: Mapping[str, str | Mapping[str, Any]] | None,
    threshold: float,
    field_thresholds: dict[str, float] | None = None,
    default_field_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    expected_subject: ExpectedSubject | None = None,
    min_confidence: float | None = None,
) -> bool:
    """True when this reply already fills the requested schema at high confidence.

    A later variation must not be sent once this is true. When the consumer
    sent per-field thresholds, each field is judged by its own number, and a
    requested field the map omits by ``default_field_threshold``. It never
    borrows ``threshold``, the agreement bar. A schema-less reply is sufficient
    only when it also contains a non-metadata field. A reply about another
    company, or below ``min_confidence``, is never sufficient: it does not vote.
    """
    if not isinstance(result, SonarResponse):
        return False
    if _is_non_json_reply(result.data):
        return False
    if expected_subject is not None and _names_another(result, expected_subject):
        return False
    try:
        validated = validate_response(result.data, target_schema)
    except ValidationError:
        return False
    if not _is_confident(validated, min_confidence):
        return False
    # validate_response already normalized it; a single reply's field score
    # is exactly this assertion (consensus_engine._field_score), so early stop
    # and the downstream score agree.
    confidence = normalize_confidence(validated.get("confidence"))
    if not target_schema:
        if field_thresholds:
            return False
        return confidence >= threshold and _has_non_metadata_field(validated)
    for name in target_schema:
        if name == "confidence":
            continue
        if validated.get(name) in (None, "", [], {}):
            return False
        if field_thresholds is not None:
            if confidence < field_thresholds.get(name, default_field_threshold):
                return False
        elif confidence < threshold:
            return False
    return True


def _reply_gives_most(
    result: Any, target_schema: Mapping[str, str | Mapping[str, Any]] | None, *bars: Any
) -> bool:
    """True when this reply is sufficient for the fields it gives, at least half of those asked."""
    if not target_schema or not isinstance(result, SonarResponse):
        return False
    try:
        validated = validate_response(result.data, target_schema)
    except ValidationError:
        return False
    given = {
        name: declared
        for name, declared in target_schema.items()
        if name != "confidence" and validated.get(name) not in (None, "", [], {})
    }
    return (
        bool(given)
        and 2 * len(given) >= len(target_schema.keys() - {"confidence"})
        and _reply_is_sufficient(result, given, *bars)
    )


# Key perplexity_client.SonarResponse.data uses for a reply that was not JSON.
NON_JSON_REPLY_KEY = "_raw"


def _is_non_json_reply(data: Any) -> bool:
    """True only for perplexity_client's exact non-JSON fallback, {"_raw": text}.

    A parsed object that happens to carry a "_raw" key among real fields, and any
    other payload (a JSON null, number or boolean), is left to validate_response.
    """
    return isinstance(data, dict) and data.keys() == {NON_JSON_REPLY_KEY}


async def _collect_variations(
    *,
    call: Any,
    variation_count: int,
    target_schema: Mapping[str, str | Mapping[str, Any]] | None,
    threshold: float,
    field_thresholds: dict[str, float] | None = None,
    default_field_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    expected_subject: ExpectedSubject | None = None,
    min_confidence: float | None = None,
    stop_when_partial: bool = False,
) -> list[Any]:
    """Stop after a sufficient reply. Later variations run together.

    The first call stays sequential so a complete reply does not spend the
    rest of the budget. When that reply is incomplete, every remaining
    variation is gathered at once so the collection is bounded by the slowest
    call rather than the sum of their latencies. ``stop_when_partial`` also ends
    the collection on a confident first reply that gives most of the fields.
    """
    if variation_count <= 0:
        return []

    async def _one() -> Any:
        try:
            return await call()
        except Exception as exc:
            return exc

    started = time.monotonic()
    first = await _one()
    # How long a failed call took says nothing about how long an answer takes.
    took = 0.0 if isinstance(first, Exception) else time.monotonic() - started
    results: list[Any] = [first]
    bars = (
        threshold,
        field_thresholds,
        default_field_threshold,
        expected_subject,
        min_confidence,
    )
    if _reply_is_sufficient(first, target_schema, *bars) or (
        stop_when_partial and _reply_gives_most(first, target_schema, *bars)
    ):
        logger.info(
            "variation_short_circuit",
            calls_made=len(results),
            budget=variation_count,
        )
        return results
    remaining = variation_count - 1
    if remaining <= 0:
        return results
    with further_call_scope(took):
        rest = await asyncio.gather(*[_one() for _ in range(remaining)])
    results.extend(rest)
    return results


def _process_variation_results(
    results: list[Any],
    target_schema: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], int]:
    """Partition gather results into valid responses, raw payloads, errors, and token total."""
    valid: list[dict[str, Any]] = []
    raw_payloads: list[dict[str, Any]] = []
    errors: list[str] = []
    total_tokens = 0
    for result in results:
        if isinstance(result, Exception):
            errors.append(f"{type(result).__name__}: {result}")
            logger.warning("variation_failed", error=str(result))
            continue
        if not isinstance(result, SonarResponse):
            continue
        total_tokens += result.tokens_used
        raw_payloads.append(result.data)
        if _is_non_json_reply(result.data):
            # perplexity_client keeps a non-JSON reply as {"_raw": ...}; it is a
            # failed variation, never a field set that votes in consensus.
            errors.append("validation: non_json_reply")
            logger.warning("variation_non_json_reply")
            continue
        try:
            validated = validate_response(result.data, target_schema)
            valid.append(validated)
        except ValidationError as e:
            errors.append(f"validation: {e}")
    return valid, raw_payloads, errors, total_tokens


async def enrich_batch(
    requests: list[EnrichRequest],
    settings: Settings,
    kb_resolver,
    idem_store: IdempotencyStore | None = None,
    *,
    idempotency_scope: str | None = None,
) -> list[EnrichResponse]:
    """Batch enrichment with bounded concurrency."""
    sem = asyncio.Semaphore(10)

    async def _bounded(req: EnrichRequest) -> EnrichResponse:
        async with sem:
            return await enrich_entity(
                req, settings, kb_resolver, idem_store, idempotency_scope=idempotency_scope
            )

    results = await asyncio.gather(*[_bounded(r) for r in requests])
    return list(results)
