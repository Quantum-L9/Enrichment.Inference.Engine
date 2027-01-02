"""
Convergence Controller — Multi-pass enrichment→inference loop.

Orchestrates the Schema Discovery Loop:
  Each pass: enrich → infer → convergence check → continue or stop.
  Pass 1 stops the loop when the requested fields already clear their bars.
  The improvement-delta check starts on pass 2, once a prior pass exists.

Config: max_passes=3, convergence_threshold=2.0, min_delta=0.05

Uncertainty (D-9 v2, issue #266): U_mean = 10 * (1 - mean c*) is reported as
the diagnostic uncertainty_score; U_action = 10 * (1 - min c*) over the same
required fields drives the planner. The loop converges only when every deciding
field is ready (present value, effective confidence at its own threshold); every
other stop is a bounded termination, never convergence.

Consumed by: chassis handlers.py (action="enrich" with mode="converge")
Produces: Final EnrichResponse with merged fields from all passes + inference results
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

import structlog

from ..core.config import Settings
from ..core.sonar_clamp import clamp_from
from ..models.loop_schemas import PassContext
from ..models.schemas import (
    DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    EnrichRequest,
    EnrichResponse,
    resolve_field_thresholds,
)
from ..services.graph_return_channel import (
    REJECT_FIELD_NOT_IN_SCHEMA,
    REJECT_TYPE_MISMATCH,
    EnrichmentTarget,
    GraphReturnChannel,
    GraphReturnClaim,
)
from ..services.idempotency import IdempotencyStore
from ..services.prompt_builder import unwrap_envelope
from ..services.providers.spend import spend_scope
from ..services.request_deadline import (
    DEADLINE_CUT_CALLS,
    REQUEST_DEADLINE_EXHAUSTED,
    current_deadline,
    further_call_scope,
)
from ..utils.safe_convert import is_placeholder
from .convergence.acquisition_order import latest_withheld
from .convergence.confidence_tracker import (
    UNCERTAINTY_POLICY,
    UNCERTAINTY_SCALE,
    ConfidenceTracker,
    normalize_confidence,
)
from .convergence.convergence_config import ConvergenceConfig  # NEW
from .convergence.corrective_retrieval import planner_unlock_inputs
from .convergence.cost_tracker import CostTracker
from .convergence.field_evidence import (
    CONSENSUS_SOURCE,
    RESPONSE_CONTRACT_V2,
    EvidenceContractError,
    add_input_evidence,
    attach_disputed_properties,
    build_field_evidence,
    build_proposals,
    check_response_v2,
    merge_observation_evidence,
    proposed_evidence,
)
from .convergence.observation_evidence import (
    inadmissible_sources,
    observation_evidence,
    qualified_observation_evidence,
)
from .convergence.observation_premises import Qualification, premises_enabled, qualify
from .enrichment_orchestrator import NON_JSON_REPLY_KEY
from .field_classifier import DomainClassification, auto_classify_domain
from .inference.rule_loader import build_unlock_index
from .inference_bridge_adapter import InferenceBridge, _spec_nodes
from .inference_bridge_v2 import prioritize_search_targets
from .meta_prompt_planner import MetaPromptPlanner, PromptPlan
from .search_optimizer import (
    EntitySignals,
    SonarConfig,
    cap_variations,
    clamp_sonar_config,
    clamped_rate_per_1k,
    resolve_from_classification,
)
from .spec_types import (
    SCALAR_ALIASES,
    SCALAR_TYPES,
    graph_only_properties,
    value_defects,
    without_unusable_numbers,
)
from .subject_check import (
    MISMATCHED,
    ExpectedSubject,
    attach_subject_notes,
    check_subject,
    expected_subject,
)
from .sync_field_set import ITEM_PROVENANCE

logger = structlog.get_logger("convergence_controller")

MAX_PASSES = 3
CONVERGENCE_THRESHOLD = 2.0
MIN_DELTA = 0.05

# ── Module-level classification cache ──────────────────────
_classification_cache: dict[str, DomainClassification] = {}


def _cache_key(domain_spec: dict[str, Any]) -> str:
    """Content digest of the loaded spec.

    A classification is valid only for the exact spec it was computed from: two
    cartridges, or two revisions of one, never share an entry. (The former key,
    declared-domain-name plus node count, was `unknown:1` for every one-node
    native cartridge.)
    """
    canonical = json.dumps(domain_spec, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def get_or_classify_domain(domain_spec: dict[str, Any]) -> DomainClassification:
    """Classify domain fields with module-level caching."""
    key = _cache_key(domain_spec)
    if key in _classification_cache:
        logger.debug("classification_cache_hit", key=key)
        return _classification_cache[key]
    classification = auto_classify_domain(domain_spec)
    _classification_cache[key] = classification
    logger.info(
        "classification_cached",
        domain=classification.domain,
        fields=sum(classification.stats.values()),
        stats=classification.stats,
    )
    return classification


# Confidence-tracker source label for values seeded by a Gate-routed
# graph-inference-result packet (EIE-POST-F001).
GRAPH_INFERENCE_SOURCE = "graph_inference"

# Confidence-tracker source label for values this loop's InferenceBridge derived.
INFERENCE_SOURCE = "inference"

# Convergence stopped because the shared request deadline ran out. Not a
# successful convergence — see _assemble_convergence_response.
DEADLINE_EXHAUSTED_REASON = "deadline_exhausted"
# Stop reason when the planner authorized no provider variation for a pass.
NO_VARIATIONS_AUTHORIZED = "no_variations_authorized"

# Stop reason when every field a provider can answer is ready and the rules did
# not derive the rest: asking again cannot change that.
ONLY_COMPUTED_FIELDS_MISSING = "only_computed_fields_missing"
# Stop reason when the graph-only toggle is OFF and every field the request named
# is graph-only (lane L10-e): nothing can be served, and no pass runs. Also when
# every field it named is a rule's to compute: the rules run, no provider is asked.
NO_TARGETS_PLANNED = "no_targets_planned"
# L9_OBSERVATION_PREMISES_ENABLED on: a request carrying observations runs one
# inference pass over its qualified observations and plans no provider pass.
OBSERVATION_PREMISES_ONLY = "observation_premises_only"
# Cost attribution (lane L10-e). A pass's tokens go to the target set it was
# planned for; a pass carrying both sets splits in proportion to its targets.
ATTRIBUTION_BY_TARGET_SET = "target_set"
ATTRIBUTION_PROPORTIONAL = "proportional"


@dataclass
class PassResult:
    """Result of a single enrichment+inference pass."""

    pass_number: int
    enriched_fields: dict[str, Any] = field(default_factory=dict)
    inferred_fields: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    tokens_used: int = 0
    search_plan: PromptPlan | None = None
    sonar_config: SonarConfig | None = None
    inference_fired: int = 0
    per_field_confidence: dict[str, float] = field(default_factory=dict)  # NEW
    graph_seeded_fields: dict[str, Any] = field(default_factory=dict)
    inference_provenance: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Fields valid replies spoke to and this pass did not admit (response v2).
    withheld_fields: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Per field, whether its replies described the requested company (subject_check).
    subject_notes: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Per list field, the numbers its replies did not agree on (response v2 section 14).
    disputed_properties: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    # The enrichment pass's own outcome (F-003): a failed pass must not be
    # folded into a "completed" converge as though it had merely found nothing.
    state: str = "completed"
    failure_reason: str | None = None
    # Diagnostic U_mean after this pass (WU-02, D-9 v2); None when the pass
    # failed and both scores were carried forward unchanged.
    uncertainty: float | None = None
    # Operational U_action after this pass (D-9 v2). Internal: it drives the
    # next pass's plan and is logged, never serialized into the response.
    action_uncertainty: float | None = None
    # Lane L10-e: this pass's tokens by the target set it was planned for.
    tokens_crm_targets: int = 0
    tokens_graph_only_targets: int = 0
    attribution: str = ATTRIBUTION_BY_TARGET_SET
    stopped_by_deadline: bool = False


@dataclass
class ConvergenceState:
    """Accumulated state across all passes."""

    known_fields: dict[str, Any] = field(default_factory=dict)
    # L9_OBSERVATION_PREMISES_ENABLED on: the request's qualified observations.
    # None with the flag off; the answer then states observations unqualified.
    observation_qualification: Qualification | None = None
    confidence_map: dict[str, float] = field(default_factory=dict)
    inferred_fields: dict[str, Any] = field(default_factory=dict)
    pass_results: list[PassResult] = field(default_factory=list)
    total_tokens: int = 0
    # True only when every deciding field met its own threshold. A loop that
    # stopped on budget, deadline, insufficient improvement, max passes or an
    # unsatisfied verification pass terminated without converging; the reason
    # is in convergence_reason.
    converged: bool = False
    convergence_reason: str = ""
    unlock_map: dict[str, float] = field(default_factory=dict)
    # D-9 v2 keeps two scores over one population. Nothing is known before pass
    # 1, which is cold start: both seed at the maximum, so the discovery pass
    # gets the largest variation budget, not the smallest.
    # Diagnostic U_mean: the public uncertainty_score.
    uncertainty_score: float = UNCERTAINTY_SCALE
    # Operational U_action: what the planner receives.
    action_uncertainty: float = UNCERTAINTY_SCALE
    # L2 consolidation: the eligible missing inputs of blocked derivations from
    # the previous pass's inference, with their unlock score. Empty on pass 1.
    # An input to the planner only: it launches no pass and no provider call.
    planner_unlock_inputs: dict[str, float] = field(default_factory=dict)
    # Fields a provider returned that the admission boundary refused; cleared
    # for a field once a later pass supplies an admitted value.
    refused_fields: set[str] = field(default_factory=set)
    # Fields any reply about this company gave a value for, usable or not; None
    # until one such reply is heard.
    mentioned_fields: set[str] | None = None
    # The latest admitted value a provider returned per field: all a later pass
    # may show a provider beside the request's identity facts.
    provider_returned: dict[str, Any] = field(default_factory=dict)
    # The pass the request deadline kept from starting; it has no result, so no
    # entry in `pass_results` either.
    pass_not_started: int | None = None


async def run_convergence_loop(
    request: EnrichRequest,
    settings: Settings,
    kb_resolver,
    idem_store: IdempotencyStore | None = None,
    enricher=None,
    inference_rules: list[dict] | None = None,
    domain_hints: dict[str, Any] | None = None,
    domain_spec: dict[str, Any] | None = None,
    convergence_config: ConvergenceConfig | None = None,  # NEW
    tenant_id: str | None = None,
    entity_id: str | None = None,
    response_contract: str | None = None,
    subject: Mapping[str, str] | None = None,
    observations: tuple[Mapping[str, Any], ...] = (),
    node_label: str | None = None,
    graph_only_capture: dict[str, Any] | None = None,
    field_confidence_capture: dict[str, Any] | None = None,
) -> EnrichResponse:
    """
    Multi-pass convergence loop.

    Parameters
    ----------
    request : EnrichRequest
        The original enrichment request from Odoo/Salesforce/CLI.
    settings : Settings
        L9 env-var-driven settings.
    kb_resolver : KBResolver
        Selective KB fragment injector.
    idem_store : IdempotencyStore | None
        Redis idempotency cache.
    enricher : callable | None
        The single-pass enrich_entity function. Injected to avoid circular import.
    inference_rules : list[dict] | None
        YAML-loaded inference rules for this domain.
    domain_hints : dict | None
        enrichment_hints from domain YAML (priority_fields, objective_template, etc.)
    domain_spec : dict | None
        Full domain YAML for field classification and search optimization.
    convergence_config : ConvergenceConfig | None
        Convergence behavior settings (thresholds, pass limits).
    tenant_id, entity_id : str | None
        Identity of the entity being converged. When both are set, each pass
        first consumes this entity's GraphReturnChannel targets — the
        graph-inference-result values CEG sent back through Gate — so graph
        inference feeds the pass it precedes. Without both, no tenant's queue
        is read: a target is never applied across a tenant or entity boundary.
    response_contract : str | None
        None answers in v1. ``eie.converge.response/v2`` adds per-field evidence
        (docs/contracts/converge/response.v2.md). Any other value is refused.
    subject : Mapping[str, str] | None
        The request's resolved ``subject`` (``type``, ``role``), echoed into
        every evidence entry's identity. Never derived here.
    observations : tuple of mappings
        Request v2.1 observations, already validated against the cartridge. They
        are evidence only, folded into a v2 response; they never steer the loop.
    node_label : str | None
        The ontology node the request addresses, resolved by the caller (F06):
        the v2 request's resolved node, else the v1 body's ``node_label``, else
        the spec's only node. Inference is bound to it -- only that node's rules
        run and only its declarations build the derivation graph. None (a
        multi-node spec named no node, or no domain resolved) runs exactly what
        ran before node binding. Never chosen here.
    """
    if response_contract not in (None, RESPONSE_CONTRACT_V2):
        raise ValueError(f"unsupported_contract: {response_contract!r}")
    start = time.monotonic()
    state = ConvergenceState()
    # EIE-PR-U01: one admission boundary. Every declared property entering
    # operational state satisfies its declaration, whatever its origin, and an
    # inference executor consults it before a derived value can feed another.
    declarations = _field_declarations(domain_spec, node_label)
    bridge = InferenceBridge(
        rules=inference_rules or [],
        domain_spec=domain_spec,
        node=node_label,
        admit=_admission(declarations),
        # E5b (proposed): a rule condition may compare two fields (`value_from`).
        field_references=bool(getattr(settings, "l9_rule_field_references_enabled", False)),
    )
    # OD-4 (L9_OBSERVATION_PREMISES_ENABLED, default off): qualified request
    # observations become inference premises, never facts of the answer. Off,
    # `qualification` is None and nothing below reads observations.
    qualification: Qualification | None = None
    premises: dict[str, Any] = {}
    if observations and premises_enabled(settings, tenant_id):
        qualification = qualify(observations, declarations)
        state.observation_qualification = qualification
        premises = _typed_entries(
            qualification.premises(), declarations, origin="observation", pass_num=0
        )
        if qualification.unit_mismatches():
            logger.info(
                "observation_premise_unit_mismatch",
                fields=qualification.unit_mismatches(),
            )
    # The request's own facts are an origin too. The original request is kept
    # for evidence and identity; everything operational -- state, the planner,
    # each pass request -- reads only its admitted facts. An off-type value is
    # held as None: an unknown the loop may still find, never a fact.
    # Lane L10-e: the request's graph-only toggle, resolved in one place
    # (EnrichRequest.graph_only_targets_enabled). OFF excludes every target the
    # node declares `graphonly: true` from planning; ON plans them as usual.
    # `planning` is the request the loop plans from; `request` stays the answer's
    # contract (response fields remain a subset of the request's schema).
    include_graph_only = request.graph_only_targets_enabled()
    graph_only = _graph_only_fields(domain_spec, node_label)
    # A computed field is a rule's alone: it is never asked of a provider, and a
    # value one volunteers never displaces the rule's.
    computed = _computed_fields(declarations)
    unserved = frozenset() if include_graph_only else graph_only
    excluded = unserved | computed
    planning = _without_targets(request, excluded)
    # A request that named fields, every one of them excluded, plans nothing.
    nothing_to_plan = bool(request.schema_) and not planning.schema_
    operational = planning.model_copy(
        update={"entity": _admitted_entity(request.entity, declarations)}
    )

    # ── Convergence config ─────────────────────────────────
    config = convergence_config or ConvergenceConfig()
    # F-017: gaps are fields below the loop's own threshold, not a fixed 0.7.
    # F-019: the domain's priority fields (config first, else the handlers'
    # enrichment_hints) are targeted first.
    # #237: the strict registry of the domain's condition rules and its unlock
    # index inform the planner's ranking; ordering only, never new targets.
    rule_registry = bridge.rule_registry
    # A computed field is not planned, but the answer is not ready without it.
    deciding = _without_targets(request, unserved)
    required_fields = _required_fields(deciding)
    planner = MetaPromptPlanner(
        domain_spec=domain_spec,
        rule_registry=rule_registry,
        unlock_index=(
            build_unlock_index(
                rule_registry,
                bool(getattr(settings, "l9_rule_field_references_enabled", False)),
            )
            if rule_registry is not None
            else None
        ),
        confidence_threshold=config.confidence_threshold,
        # Lane L10-e: excluded graph-only names never reach the planner, so they
        # cannot take places in its ten-target list (hints, gaps, required).
        priority_fields=[
            name
            for name in (
                config.priority_fields or (domain_hints or {}).get("priority_fields") or []
            )
            if name not in excluded
        ],
        uncertainty_threshold=config.uncertainty_threshold,
    )
    # The tracker owns the one required-field population and per-field bars
    # that readiness, U_mean and U_action are all measured over (D-9 v2).
    confidence_tracker = ConfidenceTracker(
        confidence_threshold=config.confidence_threshold,
        exclude_sources=frozenset({INFERENCE_SOURCE}),
        required_fields=required_fields,
        field_thresholds=deciding.field_thresholds,
    )

    # ── Domain classification (cached per domain) ──────────
    domain_classification: DomainClassification | None = None
    if domain_spec:
        domain_classification = get_or_classify_domain(domain_spec)
        logger.info(
            "domain_classified",
            domain=domain_classification.domain,
            stats=domain_classification.stats,
            gate_fields=sorted(domain_classification.gate_fields),
        )

    # ── Cost tracker ───────────────────────────────────────
    max_budget = getattr(settings, "max_budget_tokens", 30000)
    if config.max_budget_tokens is not None:
        # A per-run cap can only lower the deployment's budget (F-007).
        max_budget = min(max_budget, config.max_budget_tokens)
    cost_tracker = CostTracker(max_budget_tokens=max_budget)
    # D11: under the operator's spend clamp the tracker prices the model and
    # context that are sent, including the settings-fallback path that resolves
    # no SonarConfig; a resolved config re-sets the same rate each pass.
    clamped_rate = clamped_rate_per_1k(clamp_from(settings), str(settings.perplexity_model))
    if clamped_rate is not None:
        cost_tracker._rate_per_1k = clamped_rate
    # Only the default enricher takes the planner's authorization keyword.
    default_enricher = enricher is None

    # Seed known_fields from the entity's existing data
    state.known_fields = {k: v for k, v in operational.entity.items() if v is not None}

    # The company every reply must describe: the request's own identity, never a
    # value a pass found. None when the cartridge declares no name to compare.
    requested_subject = expected_subject(domain_spec, node_label, operational.entity)

    # A4: what each pass did with the graph-return targets it leased.
    graph_ledger = GraphConsumption()

    for pass_num in range(1, config.max_passes + 1):
        if nothing_to_plan and computed.isdisjoint(request.schema_ or ()):
            logger.info("no_targets_planned", excluded_graph_only=sorted(excluded))
            state.convergence_reason = NO_TARGETS_PLANNED
            break
        confidence_tracker.begin_pass(pass_num)
        logger.info(
            "pass_started",
            pass_number=pass_num,
            known_fields=len(state.known_fields),
            inferred_fields=len(state.inferred_fields),
        )

        # ── Deadline check ────────────────────────────────
        # E5 at pass granularity: a shared request deadline stops the loop
        # before it opens a pass it cannot finish and still respond.
        deadline = current_deadline()
        if deadline is not None and deadline.attempt_timeout(further=pass_num > 1) is None:
            logger.info(
                "deadline_exhausted",
                pass_number=pass_num,
                remaining_s=round(deadline.remaining(), 3),
            )
            state.pass_not_started = pass_num
            state.convergence_reason = DEADLINE_EXHAUSTED_REASON
            break

        # ── Budget check ──────────────────────────────────
        if not cost_tracker.can_continue():
            logger.info("budget_exhausted", total_tokens=cost_tracker.total_tokens)
            state.convergence_reason = "budget_exhausted"
            break

        # --- GRAPH RETURN (EIE-POST-F001) ---
        # Before planning, so the planner and this pass's request see it.
        graph_seeded: dict[str, Any] = {}
        if tenant_id and entity_id:
            graph_seeded = _apply_graph_targets(
                await _claim_graph_targets(graph_ledger, tenant_id, entity_id),
                state,
                confidence_tracker,
                pass_num,
                declared_fields=_declared_fields(domain_classification),
                declarations=declarations,
                ledger=graph_ledger,
            )

        if qualification is not None or nothing_to_plan:
            # An observation-bearing request, or one that names only computed
            # fields, asks no provider: one inference pass over the request's
            # facts, graph returns and qualified premises.
            pass_result = PassResult(pass_number=pass_num, graph_seeded_fields=graph_seeded)
            _inference_pass(
                pass_result,
                state,
                confidence_tracker,
                bridge,
                pass_num,
                premises=premises,
                qualification=qualification,
                entity=operational.entity,
            )
            state.uncertainty_score = confidence_tracker.uncertainty(required_fields)
            state.action_uncertainty = confidence_tracker.action_uncertainty(required_fields)
            pass_result.uncertainty = state.uncertainty_score
            pass_result.action_uncertainty = state.action_uncertainty
            state.pass_results.append(pass_result)
            state.convergence_reason = (
                NO_TARGETS_PLANNED if qualification is None else OBSERVATION_PREMISES_ONLY
            )
            logger.info(
                "observation_premises_pass",
                pass_number=pass_num,
                premises=sorted(premises),
                derived=sorted(pass_result.inferred_fields),
            )
            break

        # --- META-PROMPT PLANNING ---
        # D-9 v2: the planner receives the operational U_action, never U_mean.
        pass_context = PassContext(
            pass_number=pass_num,
            budget_remaining=cost_tracker.budget_remaining(),
            previous_uncertainty=state.action_uncertainty,
        )
        search_plan: PromptPlan = planner.plan_pass(
            # The request's null fields stay visible as gaps (F-016); known_fields
            # drops None values on seeding.
            entity_state={
                name: value
                for name, value in {**operational.entity, **state.known_fields}.items()
                if name not in excluded
            },
            pass_context=pass_context,
            field_confidences=confidence_tracker.get_all_confidences(),
            uncertainty_score=state.action_uncertainty,
            required_fields=_required_fields(planning),
            field_thresholds=planning.field_thresholds,
            deciding_fields=confidence_tracker.deciding_fields(),
            # Tie-break only: what earlier passes' replies said and withheld.
            withheld_fields=latest_withheld(pr.withheld_fields for pr in state.pass_results),
            unlock_inputs=state.planner_unlock_inputs,
        )

        # ── Inference-unlock target prioritization ─────────
        # Prefer the unlock_map from the *previous* pass's inference (stored on
        # state after that pass). Empty on Pass 1. Reorders existing priority
        # fields only — never adds or drops targets.
        if state.unlock_map and search_plan.priority_fields:
            field_map = domain_classification.field_map if domain_classification else None
            search_plan.priority_fields = prioritize_search_targets(
                search_plan.priority_fields,
                state.unlock_map,
                field_map,
            )
            logger.info(
                "search_targets_prioritized_by_unlock",
                pass_number=pass_num,
                top_targets=search_plan.priority_fields[:3],
            )

        # ── Graph-only exclusion (lane L10-e) ──────────────
        # The planner never sees an excluded name (its inputs are filtered above);
        # this keeps the invariant for anything that reorders the plan afterwards.
        if excluded and search_plan.priority_fields:
            search_plan.priority_fields = [
                n for n in search_plan.priority_fields if n not in excluded
            ]

        # ── Follow-up for what no reply mentions ──────────
        # Asking a full budget again for a field every reply left out buys
        # nothing: one targeted request does. Its lone reply replaces no field
        # that is already ready.
        follow_up = _only_unmentioned_missing(state, required_fields, confidence_tracker)
        settled = (
            {name for name in confidence_tracker.fields if confidence_tracker.field_ready(name)}
            if follow_up
            else set()
        )
        if follow_up:
            search_plan.variation_count = min(search_plan.variation_count, 1)

        # ── Variation authority (post-#320 F2) ────────────
        # The planner's pass budget, capped by the caller, is the only count.
        # A zero is a real zero: no provider call, and the loop says why.
        pass_cap = _pass_variation_cap(request, search_plan)
        if pass_cap <= 0:
            logger.info("no_variations_authorized", pass_number=pass_num)
            state.convergence_reason = NO_VARIATIONS_AUTHORIZED
            break

        # ── Resolve optimal Sonar config for this pass ────
        sonar_config: SonarConfig | None = None
        if domain_classification and search_plan:
            total_domain_fields = sum(domain_classification.stats.values())
            null_field_count = max(0, total_domain_fields - len(state.known_fields))
            gate_critical_missing = len(
                domain_classification.gate_fields - set(state.known_fields.keys())
            )
            signals = EntitySignals(
                null_count=null_field_count,
                known_count=len(state.known_fields),
                avg_confidence=(
                    sum(state.confidence_map.values()) / max(len(state.confidence_map), 1)
                ),
                gate_fields_missing=gate_critical_missing,
                has_website=bool(state.known_fields.get("website")),
                pass_number=pass_num,
                allocated_tokens=cost_tracker.budget_remaining(),
            )
            # The planner owns the count (post-#320 F2): the optimizer picks
            # model, context, filters and tokens for the authorized count and
            # the cost estimate is computed for it. cap_variations stays as the
            # mechanical hard cap (#320); with one owner it never changes it.
            sonar_config = resolve_from_classification(
                search_plan_mode=search_plan.mode,
                target_fields=search_plan.priority_fields or [],
                signals=signals,
                classification=domain_classification,
                budget_tokens=cost_tracker.budget_remaining(),
                authorized_variations=pass_cap,
            )
            sonar_config = cap_variations(sonar_config, pass_cap)
            # D11: the operator's spend clamp pins model and context, and the
            # cost estimate below follows what will actually be sent.
            sonar_config = clamp_sonar_config(sonar_config, clamp_from(settings))
            logger.info(
                "sonar_config_resolved",
                pass_number=pass_num,
                model=sonar_config.model.value,
                context_size=sonar_config.search_context_size.value,
                variations=sonar_config.variations,
                estimated_cost=sonar_config.estimated_cost_per_call,
                disable_search=sonar_config.disable_search,
                reason=sonar_config.resolution_reason,
            )

            # Wire cost estimate into tracker
            if sonar_config.estimated_cost_per_call > 0:
                cost_tracker._rate_per_1k = _rate_from_sonar_config(sonar_config)

        # --- BUILD PASS-SPECIFIC REQUEST ---
        pass_request = _build_pass_request(
            operational,
            search_plan,
            state,
            pass_num,
            confidence_threshold=config.confidence_threshold,
            domain_spec=domain_spec,
            declarations=declarations,
        )

        # --- SINGLE-PASS ENRICHMENT ---
        # The default enricher receives the planner's authorization so its
        # single-pass heuristic never re-decides the count. An injected
        # enricher keeps its existing call contract.
        enrich_kwargs: dict[str, Any] = {"sonar_config": sonar_config}
        if enricher is None:
            from ..engines.enrichment_orchestrator import enrich_entity

            enricher = enrich_entity
        if default_enricher:
            enrich_kwargs["authorized_variations"] = pass_cap
            enrich_kwargs["provider_returned"] = state.provider_returned
            if response_contract is not None:
                # Only a v2 answer needs it; a v1 call is exactly what it was.
                enrich_kwargs["report_withheld"] = True
            if requested_subject is not None:
                enrich_kwargs["expected_subject"] = requested_subject
            declared_minimum = (domain_hints or {}).get("min_confidence")
            if declared_minimum is not None:
                enrich_kwargs["min_confidence"] = declared_minimum
            if pass_num < config.max_passes:
                enrich_kwargs["stop_when_partial"] = True

        further_call = further_call_scope() if pass_num > 1 else nullcontext()
        with spend_scope() as pass_spend, further_call:
            pass_response: EnrichResponse = await enricher(
                pass_request,
                settings,
                kb_resolver,
                idem_store,
                **enrich_kwargs,
            )
        if search_plan is not None:
            search_plan.variation_count = pass_response.variation_count

        # --- COLLECT ENRICHED FIELDS ---
        # A failed pass is not evidence. Whatever fields its response carries
        # (an injected enricher may return some) are dropped here, before they
        # can reach state, the tracker, inference or the convergence check.
        # Its tokens are still accounted and its failure still recorded.
        provider_fields = pass_response.fields or {}
        if pass_response.state == "failed" and provider_fields:
            logger.warning(
                "failed_pass_fields_discarded",
                pass_number=pass_num,
                fields=sorted(provider_fields),
                failure_reason=pass_response.failure_reason,
            )
            provider_fields = {}
        provider_fields = {
            k: v for k, v in provider_fields.items() if k not in computed and k not in settled
        }
        mentioned = _mentioned_fields(pass_response, requested_subject)
        if mentioned is not None:
            state.mentioned_fields = (state.mentioned_fields or set()) | (mentioned - computed)
        pass_result = PassResult(
            pass_number=pass_num,
            enriched_fields=provider_fields,
            confidence=pass_response.confidence,
            tokens_used=pass_response.tokens_used,
            search_plan=search_plan,
            sonar_config=sonar_config,
            graph_seeded_fields=graph_seeded,
            state=pass_response.state,
            failure_reason=pass_response.failure_reason,
            stopped_by_deadline=_stopped_by_deadline(pass_response),
        )
        (
            pass_result.tokens_crm_targets,
            pass_result.tokens_graph_only_targets,
            pass_result.attribution,
        ) = _attribute_tokens(pass_response.tokens_used, pass_request, graph_only)

        # NEW: Extract per-field confidence from consensus engine
        per_field_conf = {}
        if pass_response.feature_vector:
            per_field_conf = pass_response.feature_vector.get("per_field_confidence", {})
        pass_result.per_field_confidence = per_field_conf
        pass_result.withheld_fields = (pass_response.feature_vector or {}).get(
            "withheld_fields"
        ) or {}
        pass_result.subject_notes = (pass_response.feature_vector or {}).get("subject_notes") or {}
        pass_result.disputed_properties = (pass_response.feature_vector or {}).get(
            "disputed_properties"
        ) or {}

        # Merge into accumulated state with per-field confidence. Provider
        # admission already checked these; the merge re-checks them so no
        # origin, an injected enricher included, writes an off-type value.
        pass_result.enriched_fields = _typed_entries(
            pass_result.enriched_fields, declarations, origin="provider", pass_num=pass_num
        )
        state.refused_fields |= set(provider_fields) - set(pass_result.enriched_fields)
        state.refused_fields -= set(pass_result.enriched_fields)
        state.provider_returned.update(pass_result.enriched_fields)
        for field_name, value in pass_result.enriched_fields.items():
            field_conf = normalize_confidence(
                per_field_conf.get(field_name, pass_response.confidence)
            )
            state.known_fields[field_name] = value
            state.confidence_map[field_name] = field_conf
            # Provider evidence for a field this loop had inferred makes it a
            # fact: it is no longer a derivation to re-run or retract.
            state.inferred_fields.pop(field_name, None)

            # NEW: Update confidence tracker
            confidence_tracker.update_field(
                name=field_name,
                value=value,
                confidence=field_conf,
                pass_num=pass_num,
                source="consensus",
            )

        state.total_tokens += pass_result.tokens_used
        cost_tracker.record_pass(
            pass_num,
            pass_result.tokens_used,
            # P1: what the pass spent at non-Perplexity providers, at list price.
            priced_tokens=min(pass_spend.priced_tokens, pass_result.tokens_used),
            priced_cost_usd=pass_spend.cost_usd,
        )

        # --- INFERENCE PASS ---
        inference_result = _inference_pass(pass_result, state, confidence_tracker, bridge, pass_num)

        # The planner's next-pass input: what the blocked derivations still lack.
        # A caller-supplied schema is the whole output contract: a prerequisite
        # it does not name is never asked of the provider, so it must not steer
        # the search configuration or its cost either.
        state.planner_unlock_inputs = _planner_unlock_inputs(
            inference_result,
            declared=(
                (frozenset(declarations) & frozenset(planning.schema_ or declarations))
                if declarations
                else None
            ),
            excluded=excluded,
            withheld=frozenset(
                latest_withheld(pr.withheld_fields for pr in state.pass_results)
                | latest_withheld([pass_result.withheld_fields])
            ),
            refused=frozenset(state.refused_fields),
            derived=_derivation_targets(declarations),
        )

        # --- UNCERTAINTY (WU-02 / F-002, D-9 v2) ---
        # Both scores are recomputed over the same required-field population
        # after every successful pass. U_mean is reported; U_action drives the
        # next pass's mode and variation budget. A failed pass learned nothing,
        # so both carry forward.
        if pass_result.state != "failed":
            state.uncertainty_score = confidence_tracker.uncertainty(required_fields)
            state.action_uncertainty = confidence_tracker.action_uncertainty(required_fields)
            pass_result.uncertainty = state.uncertainty_score
            pass_result.action_uncertainty = state.action_uncertainty
        logger.info(
            "uncertainty_scored",
            pass_number=pass_num,
            policy=UNCERTAINTY_POLICY,
            u_mean=round(state.uncertainty_score, 4),
            u_action=round(state.action_uncertainty, 4),
            carried_forward=pass_result.state == "failed",
        )

        state.pass_results.append(pass_result)

        # --- CONVERGENCE CHECK ---
        # A sufficient first pass stops the loop. The improvement-delta check
        # still needs a previous pass to compare, so it stays on pass 2+.
        if confidence_tracker.has_converged():
            state.converged = True
            state.convergence_reason = _convergence_reason(request, config)
            logger.info(
                "converged_confidence_threshold",
                pass_number=pass_num,
                threshold=config.confidence_threshold,
                summary=confidence_tracker.get_pass_summary(),
            )
            break

        # The rules have run over this pass's facts, and a pass asks only for
        # requested fields, all of which are ready. Another call buys nothing.
        missing = {n for n in required_fields or [] if not confidence_tracker.field_ready(n)}
        if pass_result.state != "failed" and missing and missing <= computed:
            state.convergence_reason = ONLY_COMPUTED_FIELDS_MISSING
            logger.info(ONLY_COMPUTED_FIELDS_MISSING, pass_number=pass_num, fields=sorted(missing))
            break

        if pass_num >= 2 and not confidence_tracker.had_meaningful_improvement(
            config.min_improvement_delta
        ):
            state.convergence_reason = (
                f"insufficient_improvement_delta_{config.min_improvement_delta}"
            )
            logger.info(
                "converged_insufficient_improvement",
                pass_number=pass_num,
                min_delta=config.min_improvement_delta,
            )
            break

        # A verification pass that did not make every field ready ends the loop
        # without converging: one bounded check, not a claim of readiness.
        if search_plan.mode == "verification":
            state.convergence_reason = "verification_pass_complete"
            break
    else:
        # The for-loop ran out of passes without any stop condition firing.
        state.convergence_reason = "max_passes_reached"

    # No pass got an answer and time ended the last one: whatever check happened to
    # end the loop, it was the deadline that stopped the request.
    passes = state.pass_results
    if passes and passes[-1].stopped_by_deadline and all(pr.state == "failed" for pr in passes):
        state.convergence_reason = DEADLINE_EXHAUSTED_REASON

    await _settle_graph_consumption(graph_ledger, _consumption_key(request, tenant_id, entity_id))
    elapsed = int((time.monotonic() - start) * 1000)
    response = _assemble_convergence_response(
        state,
        request,
        elapsed,
        domain_classification,
        cost_tracker,
        confidence_tracker,
        inference_context=bridge.describe(),
        graph_only_targets=include_graph_only,
        response_contract=response_contract,
        subject=subject,
        entity_id=entity_id,
        observations=observations,
        graph_only_capture=graph_only_capture,
    )
    # Lanes L10-c2 (v1) and L10-c3 (v2): each admitted field's consensus field
    # score, for the graph leg only (M-XCONF).
    _capture_v1_confidences(
        field_confidence_capture,
        response,
        confidence_tracker,
        state,
        graph_only=graph_only_capture,
    )
    return response


def _stopped_by_deadline(response: EnrichResponse) -> bool:
    """Whether time cut a provider call of this pass, or kept one from starting."""
    return (response.failure_reason or "").startswith(REQUEST_DEADLINE_EXHAUSTED) or bool(
        (response.feature_vector or {}).get(DEADLINE_CUT_CALLS)
    )


def _answered_before_the_stop(
    state: ConvergenceState, request: EnrichRequest, final_fields: Mapping[str, Any]
) -> bool:
    """Whether a pass that got an answer found a value the caller asked for.

    A value only the graph seeded is none: the provider's answer did not find it.
    """
    found: set[str] = set()
    for pr in state.pass_results:
        if pr.state != "failed":
            found |= pr.enriched_fields.keys() | pr.inferred_fields.keys()
    return any(
        final_fields.get(name) is not None
        for name in found
        if request.schema_ is None or name in request.schema_
    )


def _required_fields(request: EnrichRequest) -> list[str] | None:
    """The fields whose readiness and uncertainty decide: the caller's schema.

    Every requested field except the reserved ``confidence`` key. An omitted or
    empty schema returns None: the loop keeps its schema-free discovery
    behavior and measures the deciding fields it tracks instead.
    """
    names = [name for name in (request.schema_ or {}) if name != "confidence"]
    return names or None


def _graph_only_fields(spec: Mapping[str, Any] | None, node: str | None) -> frozenset[str]:
    """The node's properties declared ``graphonly: true`` (lane L10-e).

    Resolved over the same declarations admission uses: the bound node's, else
    every node's. Read through ``spec_types.graph_only_properties`` (L10-d); no
    field, node or domain name is known here.
    """
    if not isinstance(spec, Mapping):
        return frozenset()
    found: set[str] = set()
    for props in _declaration_groups(spec, node):
        found |= graph_only_properties(props)
    return frozenset(found)


def _without_targets(request: EnrichRequest, excluded: frozenset[str]) -> EnrichRequest:
    """The request the loop plans from: ``excluded`` names dropped from its targets.

    Only the planning inputs change (``schema`` and ``field_thresholds``). The
    original request still defines the answer's contract.
    """
    if not excluded:
        return request
    update: dict[str, Any] = {}
    if request.schema_:
        update["schema_"] = {k: v for k, v in request.schema_.items() if k not in excluded}
    if request.field_thresholds:
        update["field_thresholds"] = {
            k: v for k, v in request.field_thresholds.items() if k not in excluded
        }
    return request.model_copy(update=update) if update else request


def _attribute_tokens(
    tokens: int, pass_request: EnrichRequest, graph_only: frozenset[str]
) -> tuple[int, int, str]:
    """Split one pass's tokens by the target set it was planned for.

    A pass's targets are the fields its request asked for. All CRM targets, or
    none named, go to the CRM set; all graph-only to the graph-only set. A pass
    carrying both splits in proportion to its targets (``proportional``); the
    graph-only share is rounded down, so the two shares always sum to ``tokens``.
    """
    targets = [name for name in (pass_request.schema_ or {}) if name != "confidence"]
    graph = sum(1 for name in targets if name in graph_only)
    if graph == 0:
        return tokens, 0, ATTRIBUTION_BY_TARGET_SET
    if graph == len(targets):
        return 0, tokens, ATTRIBUTION_BY_TARGET_SET
    graph_tokens = tokens * graph // len(targets)
    return tokens - graph_tokens, graph_tokens, ATTRIBUTION_PROPORTIONAL


def _cost_attribution(state: ConvergenceState, graph_only_targets: bool) -> dict[str, Any]:
    """The run's effective toggle and its tokens by target set (lane L10-e)."""
    proportional = any(pr.attribution == ATTRIBUTION_PROPORTIONAL for pr in state.pass_results)
    return {
        "graph_only_targets": graph_only_targets,
        "tokens_crm_targets": sum(pr.tokens_crm_targets for pr in state.pass_results),
        "tokens_graph_only_targets": sum(pr.tokens_graph_only_targets for pr in state.pass_results),
        "attribution": ATTRIBUTION_PROPORTIONAL if proportional else ATTRIBUTION_BY_TARGET_SET,
    }


def _convergence_reason(request: EnrichRequest, config: ConvergenceConfig) -> str:
    if request.field_thresholds:
        return "requested_fields_meet_field_thresholds"
    return f"all_fields_above_threshold_{config.confidence_threshold}"


def _own_derivations(confidence_tracker: ConfidenceTracker) -> set[str]:
    """Fields whose current value this loop's InferenceBridge derived.

    The tracker records the source of each field's latest value, so a field the
    bridge derived on an earlier pass and the provider later evidenced reads as
    a fact here, not as a derivation.
    """
    return {
        name
        for name, field_state in confidence_tracker.fields.items()
        if field_state.source_variation == INFERENCE_SOURCE
    }


def _retract_derivation(
    name: str,
    state: ConvergenceState,
    confidence_tracker: ConfidenceTracker,
    pass_num: int,
) -> None:
    """Drop a derivation whose rule did not fire over this pass's facts."""
    state.known_fields.pop(name, None)
    state.inferred_fields.pop(name, None)
    state.confidence_map.pop(name, None)
    confidence_tracker.fields.pop(name, None)
    logger.info("inference_derivation_retracted", pass_number=pass_num, field=name)


@dataclass
class GraphConsumption:
    """The graph-return targets one converge leased, and what it did with each (A4).

    Keyed by `EnrichmentTarget.intake_id`; a target from the in-process queue
    has none and is recorded nowhere.
    """

    claims: list[GraphReturnClaim] = field(default_factory=list)
    outcomes: dict[str, str] = field(default_factory=dict)
    rejections: dict[str, str] = field(default_factory=dict)
    seeded_by: dict[str, str] = field(default_factory=dict)

    def record(self, target: EnrichmentTarget, outcome: str) -> None:
        if target.intake_id is not None:
            self.outcomes[target.intake_id] = outcome

    def refuse(self, target: EnrichmentTarget, reason: str) -> None:
        if target.intake_id is not None:
            self.rejections[target.intake_id] = reason

    def seed(self, target: EnrichmentTarget) -> None:
        """`target` now holds its field; the target it displaced was outranked."""
        displaced = self.seeded_by.get(target.field_name)
        if displaced is not None and displaced != target.intake_id:
            self.outcomes[displaced] = "outranked"
        if target.intake_id is not None:
            self.seeded_by[target.field_name] = target.intake_id
        self.record(target, "seeded")


async def _claim_graph_targets(
    ledger: GraphConsumption, tenant_id: str, entity_id: str
) -> list[EnrichmentTarget]:
    """Lease this entity's graph-return targets; none when the store fails.

    A store that cannot be read leaves the targets retained for a later
    converge: this pass proceeds without them rather than failing.
    """
    try:
        claim = await GraphReturnChannel.get_instance().claim_for_entity(tenant_id, entity_id)
    except Exception as exc:  # never fail a converge on its graph-return read
        logger.warning(
            "graph_return_claim_failed",
            tenant_id=tenant_id,
            entity_id=entity_id,
            error=type(exc).__name__,
        )
        return []
    ledger.claims.append(claim)
    return claim.targets


async def _settle_graph_consumption(ledger: GraphConsumption, consumed_by: str | None) -> None:
    """Record each leased target's outcome; a failure leaves it to lease expiry."""
    channel = GraphReturnChannel.get_instance()
    for claim in ledger.claims:
        if not claim.durable:
            continue
        try:
            await channel.settle(
                claim,
                outcomes=ledger.outcomes,
                rejections=ledger.rejections,
                consumed_by=consumed_by,
            )
        except Exception as exc:  # settle failure is retried by lease expiry
            logger.warning(
                "graph_return_settle_failed",
                owner=claim.owner,
                error=type(exc).__name__,
            )


def _consumption_key(
    request: EnrichRequest, tenant_id: str | None, entity_id: str | None
) -> str | None:
    """Which converge consumed a target: the caller's idempotency key, when it sent one."""
    key = getattr(request, "idempotency_key", None)
    if key:
        return f"converge:{key}"
    if tenant_id and entity_id:
        return f"converge:{tenant_id}:{entity_id}"
    return None


def _declared_fields(classification: DomainClassification | None) -> frozenset[str] | None:
    """The tenant spec's declared fields; None when no spec declares any."""
    if classification is None or not classification.field_map:
        return None
    return frozenset(classification.field_map)


#: Every declaration of each declared property name (EIE-PR-U01).
FieldDeclarations = Mapping[str, tuple[Mapping[str, Any], ...]]


def _field_declarations(
    spec: Mapping[str, Any] | None, node: str | None
) -> dict[str, tuple[dict[str, Any], ...]] | None:
    """The declarations a value entering state is held to; None when none exist.

    A bound node supplies only its own declarations. With no node bound the
    property is ambiguous across the spec's nodes, so every declaration of the
    name applies and a value must violate none of them.
    """
    if not isinstance(spec, Mapping):
        return None
    found: dict[str, tuple[dict[str, Any], ...]] = {}
    for props in _declaration_groups(spec, node):
        for prop in props:
            name = prop["name"]
            if isinstance(name, str):
                found[name] = (*found.get(name, ()), prop)
    return found or None


def _declaration_groups(spec: Mapping[str, Any], node: str | None) -> list[list[dict[str, Any]]]:
    """Each applicable node's property declarations: the bound node's, else every node's.

    Nodes are resolved exactly as the derivation graph resolves them
    (`ontology.nodes`, `ontology.entities` or a top-level `nodes`), so admission
    and derivation always see the same declarations.
    """
    nodes = _spec_nodes(dict(spec))
    if isinstance(nodes, Mapping):  # legacy shape: nodes.{Label}.properties.{name}
        return [
            _legacy_declarations(body)
            for label, body in nodes.items()
            if node is None or str(label) == node
        ]
    if not isinstance(nodes, list):
        return []
    return [
        [dict(p) for p in entry.get("properties") or [] if isinstance(p, Mapping) and "name" in p]
        for entry in nodes
        if isinstance(entry, Mapping) and (node is None or entry.get("label") == node)
    ]


def _legacy_declarations(body: object) -> list[dict[str, Any]]:
    """A legacy node's checkable declarations: scalars with a complete shape.

    The legacy mapping declares no item or property shape for a container and
    may name a type outside the shared grammar; neither is a contract a value
    can be checked against, so neither is enforced here.
    """
    props = body.get("properties") if isinstance(body, Mapping) else None
    found: list[dict[str, Any]] = []
    for name, decl in (props or {}).items():
        if not isinstance(decl, Mapping) or not isinstance(decl.get("type"), str):
            continue
        type_name = SCALAR_ALIASES.get(decl["type"], decl["type"])
        if type_name not in SCALAR_TYPES:
            continue
        if type_name == "enum" and not isinstance(decl.get("values"), list):
            continue
        found.append({**decl, "name": str(name), "type": type_name})
    return found


def _admission(declarations: FieldDeclarations | None) -> Callable[[str, Any], bool] | None:
    """The inference executors' admission check; None when nothing is declared."""
    if not declarations:
        return None

    def admit(name: str, value: Any) -> bool:
        defect = _type_defect(name, value, declarations)
        if defect is None:
            return True
        logger.warning("typed_state_entry_refused", origin="inference", field=name, defect=defect)
        return False

    return admit


def _admitted_entity(
    entity: Mapping[str, Any], declarations: FieldDeclarations | None
) -> dict[str, Any]:
    """The request's facts with every off-type declared value held as None."""
    admitted = dict(entity)
    for name, value in entity.items():
        defect = _type_defect(name, value, declarations)
        if defect is not None:
            # A list element is held without an optional number that is unusable;
            # any other defect holds the whole value.
            usable = value
            for decl in (declarations or {}).get(name, ()):
                usable = without_unusable_numbers(usable, decl)
            kept = _type_defect(name, usable, declarations) is None
            logger.warning(
                "typed_state_entry_refused", origin="request", field=name, defect=defect, kept=kept
            )
            admitted[name] = usable if kept else None
    return admitted


def _type_defect(name: str, value: Any, declarations: FieldDeclarations | None) -> str | None:
    """Why `value` may not enter state as `name`; None when it may or is undeclared."""
    for decl in (declarations or {}).get(name, ()):
        defects = value_defects(value, decl, name)
        if defects:
            return str(defects[0])
    return None


def _inference_pass(
    pass_result: PassResult,
    state: ConvergenceState,
    confidence_tracker: ConfidenceTracker,
    bridge: InferenceBridge,
    pass_num: int,
    *,
    premises: Mapping[str, Any] | None = None,
    qualification: Qualification | None = None,
    entity: Mapping[str, Any] | None = None,
) -> Any:
    """Run the domain rules once over this pass's facts and fold the result into state.

    Rules run over facts only — the record's values, provider evidence and
    graph-seeded targets — never over this loop's own earlier derivations.
    A derivation is a function of its inputs: when a later pass moves an
    input across a rule boundary, re-running the rules replaces it (and
    re-bounds its confidence by the inputs now in the response); a
    derivation whose rule no longer fires is retracted rather than carried
    forward beside the evidence that contradicts it.

    `premises` (L9_OBSERVATION_PREMISES_ENABLED on only) are qualified request
    observations. They are read where no fact names the field, are never written
    to state, and every derivation records where each of its inputs came from.
    """
    derived_before = _own_derivations(confidence_tracker)
    facts = {k: v for k, v in state.known_fields.items() if k not in derived_before}
    confidence_map = {k: v for k, v in state.confidence_map.items() if k in facts}
    premise_inputs: dict[str, Any] = {}
    if premises:
        premise_inputs = {k: v for k, v in premises.items() if k not in facts}
        facts = {**premise_inputs, **facts}
        stated = qualification.stated_confidence() if qualification is not None else {}
        confidence_map.update({k: c for k, c in stated.items() if k in premise_inputs})
    inference_result = bridge.run(entity=facts, confidence_map=confidence_map)
    # The bridge admitted every derivation at the boundary (EIE-PR-U01), so a
    # refused value never fed a rule, the unlock map or `rules_fired`. One
    # this loop held before and that is no longer derived is retracted below.
    derived = inference_result.derived_fields
    pass_result.inferred_fields = derived
    pass_result.inference_fired = inference_result.rules_fired
    pass_result.inference_provenance = inference_result.provenance
    if qualification is not None:
        _record_input_sources(
            inference_result,
            premise_inputs,
            qualification,
            entity or {},
            confidence_tracker,
        )

    for field_name in sorted(derived_before - set(derived)):
        _retract_derivation(field_name, state, confidence_tracker, pass_num)

    for field_name, value in derived.items():
        state.inferred_fields[field_name] = value
        state.known_fields[field_name] = value
        inferred_conf = normalize_confidence(inference_result.confidence_map.get(field_name, 0.7))
        state.confidence_map[field_name] = inferred_conf

        # NEW: Update confidence tracker for inferred fields
        confidence_tracker.update_field(
            name=field_name,
            value=value,
            confidence=inferred_conf,
            pass_num=pass_num,
            source=INFERENCE_SOURCE,
        )

    if hasattr(inference_result, "unlock_map"):
        state.unlock_map = inference_result.unlock_map
    return inference_result


def _record_input_sources(
    inference_result: Any,
    premise_inputs: Mapping[str, Any],
    qualification: Qualification,
    entity: Mapping[str, Any],
    confidence_tracker: ConfidenceTracker,
) -> None:
    """A8 lineage and the A5 bound for derivations over observation premises.

    Every input of every derivation names where it came from: a premise names
    its observations' `source_ref` values; another input names the reference its
    evidence entry already uses.

    A5: an unstated premise confidence is null, never 1.0, in the lineage and in
    the arithmetic. A derivation resting on one (directly, or through a value
    derived from one in this run) has a null confidence and
    `confidence_basis: unstated_premise`; inside the loop it counts as 0.0, so it
    can never add readiness. A derivation whose premises all state a confidence
    keeps min(rule, inputs) and `confidence_basis: stated_premises`. A derivation
    with no premise is left as it was.
    """
    provenance: dict[str, dict[str, Any]] = inference_result.provenance
    premise_refs = qualification.premise_sources()
    stated = qualification.stated_confidence()
    unstated_derived: set[str] = set()
    ordered = sorted(provenance, key=lambda f: (provenance[f].get("cascade_level", 0), f))
    for field_name in ordered:
        record = provenance[field_name]
        inputs = list(record.get("inputs") or {})
        record["input_sources"] = {
            name: _input_source(
                name, premise_inputs, premise_refs, provenance, confidence_tracker, entity
            )
            for name in inputs
        }
        nulls = [
            name
            for name in inputs
            if (name in premise_inputs and name not in stated)
            or (name not in premise_inputs and name in unstated_derived)
        ]
        for name in nulls:
            record.setdefault("input_confidence", {})[name] = None
        if nulls:
            unstated_derived.add(field_name)
            record["confidence"] = None
            record["confidence_basis"] = "unstated_premise"
            inference_result.confidence_map[field_name] = 0.0
        elif any(
            name in premise_inputs
            or (name in provenance and provenance[name].get("confidence_basis") is not None)
            for name in inputs
        ):
            record["confidence_basis"] = "stated_premises"


def _input_source(
    name: str,
    premise_inputs: Mapping[str, Any],
    premise_refs: Mapping[str, list[str]],
    provenance: Mapping[str, Mapping[str, Any]],
    confidence_tracker: ConfidenceTracker,
    entity: Mapping[str, Any],
) -> list[str]:
    """Where one derivation input came from, in the reference its evidence uses."""
    if name in premise_inputs:
        return list(premise_refs.get(name, []))
    if name in provenance:
        return [f"rule:{provenance[name]['rule_id']}"]
    if name in confidence_tracker.fields:
        tracked = confidence_tracker.fields[name]
        return [f"pass:{tracked.pass_number}/{tracked.source_variation}"]
    if name in entity:
        return [f"entity.{name}"]
    return []


def _typed_entries(
    values: Mapping[str, Any],
    declarations: FieldDeclarations | None,
    *,
    origin: str,
    pass_num: int,
) -> dict[str, Any]:
    """`values` without any entry that violates its declaration; each refusal is logged."""
    kept: dict[str, Any] = {}
    for name, value in values.items():
        defect = _type_defect(name, value, declarations)
        if defect is None:
            kept[name] = value
            continue
        logger.warning(
            "typed_state_entry_refused",
            origin=origin,
            field=name,
            pass_number=pass_num,
            defect=defect,
        )
    return kept


def _apply_graph_targets(
    targets: list[EnrichmentTarget],
    state: ConvergenceState,
    confidence_tracker: ConfidenceTracker,
    pass_num: int,
    *,
    declared_fields: frozenset[str] | None = None,
    declarations: FieldDeclarations | None = None,
    ledger: GraphConsumption | None = None,
) -> dict[str, Any]:
    """Seed graph-inference targets into convergence state.

    A target fills an unknown field, or replaces a value that this loop
    produced (it has a confidence_map entry) with lower confidence. It never
    replaces a value the request's entity supplied: that is the record's own
    data, which carries no confidence here, so no inference outranks it. The
    channel has already applied CONFIDENCE_FLOOR. A target for a field the
    tenant spec does not declare is refused (`declared_fields`), and so is one
    whose value violates its field's declaration (`declarations`,
    REJECT_TYPE_MISMATCH): it is never seeded and never displaces a value
    (EIE-PR-U01). Returns the
    fields this pass actually seeded; `ledger` records every target's outcome.

    A seeded value stays a graph inference (GRAPH_INFERENCE_SOURCE): it is
    never provider evidence, a verified field or a consumer writeback.
    """
    ledger = ledger if ledger is not None else GraphConsumption()
    seeded: dict[str, Any] = {}
    for target in targets:
        name = target.field_name
        if declared_fields is not None and name not in declared_fields:
            ledger.refuse(target, REJECT_FIELD_NOT_IN_SCHEMA)
            continue
        defect = _type_defect(name, target.seed_value, declarations)
        if defect is not None:
            logger.warning(
                "typed_state_entry_refused",
                origin="graph_inference",
                field=name,
                pass_number=pass_num,
                defect=defect,
            )
            ledger.refuse(target, REJECT_TYPE_MISMATCH)
            continue
        if name in state.known_fields and name not in state.confidence_map:
            ledger.record(target, "kept_entity_value")
            continue
        if name in state.known_fields and state.confidence_map[name] >= target.source_confidence:
            ledger.record(target, "kept_stronger_value")
            continue
        state.known_fields[name] = target.seed_value
        state.inferred_fields[name] = target.seed_value
        state.confidence_map[name] = target.source_confidence
        confidence_tracker.update_field(
            name=name,
            value=target.seed_value,
            confidence=target.source_confidence,
            pass_num=pass_num,
            source=GRAPH_INFERENCE_SOURCE,
        )
        seeded[name] = target.seed_value
        ledger.seed(target)
    if seeded:
        logger.info(
            "graph_targets_applied",
            pass_number=pass_num,
            fields=sorted(seeded),
            received=len(targets),
        )
    return seeded


def _rate_from_sonar_config(config: SonarConfig) -> float:
    """Extract cost rate from sonar config for the cost tracker."""
    from .search_optimizer import CONTEXT_COST_MULTIPLIER, MODEL_COST_PER_1K

    base = MODEL_COST_PER_1K.get(config.model, 0.005)
    mult = CONTEXT_COST_MULTIPLIER.get(config.search_context_size, 1.0)
    return base * mult


def _assemble_convergence_response(
    state: ConvergenceState,
    request: EnrichRequest,
    elapsed: int,
    domain_classification: DomainClassification | None = None,
    cost_tracker: CostTracker | None = None,
    confidence_tracker: ConfidenceTracker | None = None,  # NEW
    inference_context: dict[str, Any] | None = None,
    response_contract: str | None = None,
    subject: Mapping[str, str] | None = None,
    entity_id: str | None = None,
    observations: tuple[Mapping[str, Any], ...] = (),
    graph_only_targets: bool = False,
    graph_only_capture: dict[str, Any] | None = None,
) -> EnrichResponse:
    """Build the final EnrichResponse from accumulated convergence state."""
    enriched_or_inferred: set[str] = set()
    for pr in state.pass_results:
        enriched_or_inferred.update(pr.enriched_fields.keys())
        enriched_or_inferred.update(pr.inferred_fields.keys())
        enriched_or_inferred.update(pr.graph_seeded_fields.keys())
    final_fields = {k: v for k, v in state.known_fields.items() if k in enriched_or_inferred}
    avg_confidence = sum(state.confidence_map.get(k, 0) for k in final_fields) / max(
        len(final_fields), 1
    )

    # Build per-pass inference metadata
    pass_inferences = []
    for pr in state.pass_results:
        entry: dict[str, Any] = {
            "pass": pr.pass_number,
            "mode": pr.search_plan.mode if pr.search_plan else "unknown",
            "enriched": list(pr.enriched_fields.keys()),
            "inferred": list(pr.inferred_fields.keys()),
            "graph_seeded": list(pr.graph_seeded_fields.keys()),
            "confidence": pr.confidence,
            "rules_fired": pr.inference_fired,
            "inference_provenance": pr.inference_provenance,
            "per_field_confidence": pr.per_field_confidence,  # NEW
            "uncertainty": pr.uncertainty,
        }
        if pr.sonar_config:
            entry["sonar_model"] = pr.sonar_config.model.value
            entry["sonar_context"] = pr.sonar_config.search_context_size.value
            entry["sonar_cost"] = pr.sonar_config.estimated_cost_per_call
        pass_inferences.append(entry)

    # Build feature_vector with classification + cost + confidence metadata
    feature_vector: dict[str, Any] = {}
    if request.schema_:
        # The denominator the fields API needs for real coverage (F-042).
        feature_vector["requested_fields"] = sorted(request.schema_)
    if domain_classification:
        feature_vector["domain_classification"] = domain_classification.to_dict()
    if cost_tracker:
        feature_vector["cost_summary"] = cost_tracker.to_summary(
            total_fields_discovered=len(final_fields)
        ).model_dump()
    if confidence_tracker:  # NEW
        feature_vector["confidence_tracking"] = confidence_tracker.to_dict()
    if inference_context is not None:
        # Which inference context this run executed — or why it executed none.
        # A refused rule set must not read like a run where no rule happened to fire.
        feature_vector["inference"] = inference_context
    # Lane L10-e: the effective toggle and the run's tokens by target set. Per-field
    # attribution is not available from the provider calls, so a pass that carried
    # both sets is split in proportion to its targets and the run says so.
    feature_vector["cost_attribution"] = _cost_attribution(state, graph_only_targets)
    # A run can complete on what it had when time cut a call or kept the next pass
    # from starting: it says which passes.
    cut = [pr.pass_number for pr in state.pass_results if pr.stopped_by_deadline]
    if state.pass_not_started is not None:
        cut.append(state.pass_not_started)
    if cut:
        feature_vector["passes_cut_by_deadline"] = cut

    # A loop the shared request deadline stopped before any pass found a requested
    # value has no answer. "completed" would be read by Odoo's mapper as status="ok"
    # (it derives its status from `state` alone), so it is a *bounded failure*. What
    # a pass did find arrived in time and is paid for: it stays an answer, as it does
    # when the deadline cuts the next pass instead of keeping it from starting.
    if state.convergence_reason == DEADLINE_EXHAUSTED_REASON and not _answered_before_the_stop(
        state, request, final_fields
    ):
        response_state = "failed"
        failure_reason: str | None = DEADLINE_EXHAUSTED_REASON
    elif state.convergence_reason == NO_TARGETS_PLANNED and not final_fields:
        # Lane L10-e: every requested field is graph-only and the request's own
        # toggle excludes them, or computed and no rule fired. Nothing can be
        # served: a bounded failure, never "completed" with nothing enriched,
        # and nothing is persisted.
        response_state = "failed"
        failure_reason = NO_TARGETS_PLANNED
    elif state.convergence_reason == NO_VARIATIONS_AUTHORIZED:
        # No provider call was authorized for a pass: a bounded failure,
        # never "completed" with nothing enriched.
        response_state = "failed"
        failure_reason = NO_VARIATIONS_AUTHORIZED
    elif state.pass_results and all(pr.state == "failed" for pr in state.pass_results):
        # Every enrichment pass failed: the loop stopped on a bounded failure,
        # not on convergence (F-003). Name the last pass's own reason so the
        # consumer sees why, and so no caller persists or writes this back.
        response_state = "failed"
        last_reason = state.pass_results[-1].failure_reason or "unknown"
        failure_reason = f"all_passes_failed: {last_reason}"
    else:
        response_state = "completed"
        failure_reason = None

    response = EnrichResponse(
        fields=final_fields,
        confidence=round(avg_confidence, 4),
        # Variations are provider calls, not tokens: each pass ran the number
        # of variations its search plan budgeted. The previous expression
        # summed tokens_used, which put a token total into a field the
        # consumer reads as a variation count.
        variation_count=sum(
            (pr.search_plan.variation_count if pr.search_plan is not None else 0)
            for pr in state.pass_results
        ),
        uncertainty_score=state.uncertainty_score,  # Actual uncertainty metric
        pass_count=len(state.pass_results),  # Number of passes executed
        inference_version="v3.3.0-convergence",
        processing_time_ms=elapsed,
        tokens_used=state.total_tokens,
        state=response_state,
        failure_reason=failure_reason,
        convergence_reason=state.convergence_reason or None,
        inferences=pass_inferences,
        feature_vector=feature_vector if feature_vector else None,
    )
    if response_contract is None:
        return response
    if confidence_tracker is None:
        raise ValueError("a v2 response needs the loop's confidence tracker")
    return _as_response_v2(
        response,
        state,
        request,
        confidence_tracker,
        subject,
        entity_id,
        observations,
        graph_only_capture=graph_only_capture,
        qualification=state.observation_qualification,
    )


def _capture_v1_confidences(
    capture: dict[str, Any] | None,
    response: EnrichResponse,
    confidence_tracker: ConfidenceTracker | None,
    state: ConvergenceState,
    *,
    graph_only: Mapping[str, Any] | None = None,
) -> None:
    """Hand the caller each admitted field's consensus field score (L10-c2, L10-c3).

    M-XCONF (2026-12-01): on converge v1 and v2 alike, ``X_confidence`` is
    EIE's consensus field score, the ``per_field_confidence`` of the provider
    pass's ``feature_vector`` (``consensus_engine._field_score``: bounded 0-1
    and uncalibrated). No provider reply states a per-field confidence; CEG
    addendum A2 (b) requires only a finite 0.0-1.0 float for an enriched value.
    The name keeps its L10-c2 origin; lane L10-c3 extends it to v2, where the
    graph leg no longer reads the ``field_evidence`` confidence (the tracker's
    normalised value, which stays the v2 answer's effective confidence).

    Only for an answer that completed (a failed or v2-evidence-failed one
    admits nothing; on v2 ``fields`` is already cut to the request schema), and
    only where the tracker's current value is the admitted value and came from a
    provider (consensus) pass. Inferred and graph-seeded values get nothing.
    The pass's score is passed through as the pass carried it: the tracker's
    own value is not used, because it is normalised again (clamped,
    non-numbers turned into 0.0) and falls back to the pass's overall
    confidence when the pass carried no score for the field. A field with no
    score gets nothing, so the overall response ``confidence`` is never used
    per field. The labeller validates the value (``sync_field_set.label``: an
    invalid one is omitted and logged, never clamped).
    """
    if capture is None or confidence_tracker is None or response.state != "completed":
        return
    stated = {pr.pass_number: pr.per_field_confidence or {} for pr in state.pass_results}
    # On v2 the answer is already cut to the request schema; the admitted values
    # the cut removed reach the graph leg through ``graph_only`` (L10-a2), so
    # they get their consensus score exactly as on v1, which reads them uncut.
    admitted = {**dict(graph_only or {}), **response.fields}
    for name, value in admitted.items():
        tracked = confidence_tracker.fields.get(name)
        if tracked is None or tracked.current_value != value:
            continue
        if tracked.source_variation != CONSENSUS_SOURCE:
            continue
        per_field = stated.get(tracked.pass_number, {})
        if name in per_field:
            capture[name] = per_field[name]


def _unknown_reason(state: ConvergenceState) -> str:
    """Why a requested field has no evidence, from how the loop stopped."""
    if not state.pass_results:
        return "not_attempted"
    if all(pr.state == "failed" for pr in state.pass_results):
        return "source_unavailable"
    if state.convergence_reason == "budget_exhausted":
        return "budget_exhausted"
    return "no_evidence"


def _subject_identity(
    request: EnrichRequest, subject: Mapping[str, str] | None, entity_id: str | None
) -> dict[str, Any]:
    return {
        "subject_ref": entity_id or request.entity.get("id"),
        "subject_type": (subject or {}).get("type"),
        "role": (subject or {}).get("role"),
    }


def deadline_response_v2(
    request: EnrichRequest,
    subject: Mapping[str, str] | None,
    entity_id: str | None,
    observations: tuple[Mapping[str, Any], ...],
    reason: str,
) -> EnrichResponse:
    """A v2 request stopped by the outer deadline, answered in v2 (response.v2 section 6).

    The loop's own record did not survive the cancellation, so nothing was
    produced: `fields` and `proposals` are empty, every requested field the
    request did not itself supply is `unknown` with `budget_exhausted`, and
    the request's values and observations stay evidence only.
    """
    requested = _required_fields(request) or []
    identity = _subject_identity(request, subject, entity_id)
    try:
        if not identity["subject_ref"]:
            raise EvidenceContractError("the request names no subject identity")
        evidence = build_field_evidence(
            requested=requested,
            fields={},
            produced={},
            provenance={},
            withheld={},
            entity=request.entity,
            identity=identity,
            unknown_reason="budget_exhausted",
        )
        if observations:
            evidence = merge_observation_evidence(
                evidence, observation_evidence(observations, identity)
            )
        body = {"state": "degraded", "fields": {}, "field_evidence": evidence, "proposals": []}
        check_response_v2(body, requested)
    except EvidenceContractError as exc:
        logger.warning("response_v2_evidence_refused", error=str(exc))
        return EnrichResponse(state="failed", failure_reason=f"evidence_contract_violation: {exc}")
    return EnrichResponse(
        state="degraded",
        failure_reason=reason,
        contract_version=RESPONSE_CONTRACT_V2,
        field_evidence=evidence,
        proposals=[],
    )


def _as_response_v2(
    response: EnrichResponse,
    state: ConvergenceState,
    request: EnrichRequest,
    confidence_tracker: ConfidenceTracker,
    subject: Mapping[str, str] | None,
    entity_id: str | None,
    observations: tuple[Mapping[str, Any], ...] = (),
    *,
    graph_only_capture: dict[str, Any] | None = None,
    qualification: Qualification | None = None,
) -> EnrichResponse:
    """Attach response v2 evidence, or fail the response when it cannot be stated.

    Lane L10-a2: ``graph_only_capture``, when given, receives the admitted values
    the cut to the request schema removes, for the caller's graph leg only (the
    graph-only fields a v1 caller captures from the uncut result). It is filled
    only for a completed answer whose evidence was stated, never with an observed
    or withheld name or a null value, and the response is built exactly as
    without it.
    """
    requested = _required_fields(request) or []
    # A failed response admits nothing (response.v2 section 6).
    fields = dict(response.fields) if response.state == "completed" else {}
    if request.schema_ is not None:
        # Contract v1's cut to the request schema (restrict_fields_to_schema),
        # made here, before the evidence is built: cutting `fields` afterwards
        # would leave admitted entries that `fields` no longer carries.
        fields = {name: value for name, value in fields.items() if name in request.schema_}
    provenance: dict[str, dict[str, Any]] = {}
    withheld: dict[str, dict[str, Any]] = {}
    for pr in state.pass_results:
        provenance.update(pr.inference_provenance)
        for name, record in pr.withheld_fields.items():
            withheld[name] = {**record, "pass_number": pr.pass_number}
    produced = {
        name: {
            "value": tracked.current_value,
            "confidence": tracked.confidence,
            "source": tracked.source_variation,
            "pass_number": tracked.pass_number,
        }
        for name, tracked in confidence_tracker.fields.items()
    }
    identity = _subject_identity(request, subject, entity_id)
    try:
        if not identity["subject_ref"]:
            raise EvidenceContractError("the request names no subject identity")
        evidence = build_field_evidence(
            requested=requested,
            fields=fields,
            produced=produced,
            provenance=provenance,
            withheld=withheld,
            entity=request.entity,
            identity=identity,
            unknown_reason=_unknown_reason(state),
        )
        reported = frozenset(evidence)
        if observations:
            evidence = merge_observation_evidence(
                evidence,
                observation_evidence(observations, identity)
                if qualification is None
                else qualified_observation_evidence(qualification, identity),
            )
            # A disagreement turns a produced value into a conflict, which is
            # never admitted, so `fields` is rebuilt from what stays admitted.
            fields = {name: e["value"] for name, e in evidence.items() if e["admitted"]}
        before_inputs = dict(evidence)
        inputs = add_input_evidence(
            evidence,
            reported=reported,
            produced=produced,
            provenance=provenance,
            entity=request.entity,
            identity=identity,
        )
        if qualification is not None:
            _state_inadmissible(evidence, qualification, identity)
        attach_subject_notes(
            evidence,
            {pr.pass_number: pr.subject_notes for pr in state.pass_results},
            _supplying_passes(produced, withheld),
        )
        attach_disputed_properties(
            evidence,
            {pr.pass_number: pr.disputed_properties for pr in state.pass_results},
            produced,
        )
        proposed = proposed_evidence(
            evidence,
            inputs=inputs,
            before_inputs=before_inputs,
            observed=[o["field"] for o in observations],
        )
        proposals = build_proposals(proposed, identity) if response.state == "completed" else []
        body = {
            "state": response.state,
            "fields": fields,
            "field_evidence": evidence,
            "proposals": proposals,
        }
        check_response_v2(body, requested)
    except EvidenceContractError as exc:
        # Never a partial v2 body, and never a v1 body passed off as v2.
        logger.warning("response_v2_evidence_refused", error=str(exc))
        return response.model_copy(
            update={
                "state": "failed",
                "failure_reason": f"evidence_contract_violation: {exc}",
                "fields": {},
            }
        )
    _capture_cut(graph_only_capture, response, request, produced, observations)
    return response.model_copy(
        update={
            "fields": fields,
            "contract_version": RESPONSE_CONTRACT_V2,
            "field_evidence": evidence,
            "proposals": proposals,
        }
    )


def _supplying_passes(
    produced: Mapping[str, Mapping[str, Any]], withheld: Mapping[str, Mapping[str, Any]]
) -> dict[str, int]:
    """The pass whose provider replies each entry reports, in ``build_field_evidence`` order.

    A value a rule or the graph produced reports no provider reply.
    """
    replied = {name: record["pass_number"] for name, record in withheld.items()}
    for name, record in produced.items():
        replied.pop(name, None)
        if record["source"] == CONSENSUS_SOURCE:
            replied[name] = record["pass_number"]
    return replied


def _state_inadmissible(
    evidence: dict[str, dict[str, Any]],
    qualification: Qualification,
    identity: Mapping[str, Any],
) -> None:
    """Report observations a field does not admit, beside that field's own evidence.

    They are never counted as its evidence. A field with no other entry is
    `unknown`, with the inadmissible sources stated.
    """
    for name, refused in qualification.inadmissible().items():
        entry = evidence.get(name)
        if entry is None:
            entry = {
                "state": "unknown",
                "admitted": False,
                "confidence": None,
                "sources": [],
                "derivation": None,
                "conflict": None,
                "unknown_reason": "no_admissible_evidence",
                "identity": dict(identity),
            }
            evidence[name] = entry
        entry["inadmissible_sources"] = inadmissible_sources(refused)


def _capture_cut(
    capture: dict[str, Any] | None,
    response: EnrichResponse,
    request: EnrichRequest,
    produced: Mapping[str, Any],
    observations: tuple[Mapping[str, Any], ...],
) -> None:
    """Hand the caller the admitted, non-null values the v2 cut removes (L10-a2).

    Only for a completed answer (a failed one admits nothing) and only when the
    request names a schema (otherwise nothing is cut). Admission is read from the
    final state with ``build_field_evidence``'s precedence: a value in the
    answer's uncut ``fields`` that the run produced is admitted, whatever an
    earlier pass withheld (a produced record beats a withheld one). A name the
    consumer observed is never included: it is not the run's own value.
    """
    if capture is None or response.state != "completed" or request.schema_ is None:
        return
    observed = {o.get("field") for o in observations}
    capture.update(
        {
            name: value
            for name, value in response.fields.items()
            if name not in request.schema_
            and name in produced
            and name not in observed
            and value is not None
        }
    )


def _derivation_targets(declarations: FieldDeclarations | None) -> frozenset[str]:
    """Declared fields a rule produces (``derived_from`` or computed): never provider asks."""
    return frozenset(
        name
        for name, props in (declarations or {}).items()
        if any(p.get("derived_from") or p.get("managed_by") == "computed" for p in props)
    )


def _computed_fields(declarations: FieldDeclarations | None) -> frozenset[str]:
    """Fields declared ``managed_by: computed``: only a rule produces their value."""
    return frozenset(
        name
        for name, props in (declarations or {}).items()
        if any(p.get("managed_by") == "computed" for p in props)
    )


def _mentioned_fields(response: EnrichResponse, subject: ExpectedSubject | None) -> set[str] | None:
    """Fields the pass's replies about this company gave any value for; None with no such reply.

    Read from the raw replies, so a value that was refused still counts as mentioned.
    """
    replies = [
        reply
        for reply in (response.enrichment_payload or {}).get("raw") or []
        if isinstance(reply, dict)
        and reply.keys() != {NON_JSON_REPLY_KEY}
        and (subject is None or check_subject(subject, reply) != MISMATCHED)
    ]
    if not replies:
        return None
    return {
        name
        for reply in replies
        for name, value in unwrap_envelope(reply).items()
        if value not in (None, [], {}) and not is_placeholder(value)
    }


def _only_unmentioned_missing(
    state: ConvergenceState, required: list[str] | None, tracker: ConfidenceTracker
) -> bool:
    """Replies were heard, and none mentioned any requested field that is still not ready."""
    if state.mentioned_fields is None:
        return False
    missing = {name for name in required or [] if not tracker.field_ready(name)}
    return bool(missing) and state.mentioned_fields.isdisjoint(missing)


def _provider_schema(
    schema: Mapping[str, str | dict[str, Any]],
    domain_spec: Mapping[str, Any] | None,
    declarations: FieldDeclarations | None,
) -> dict[str, str | dict[str, Any]]:
    """What the provider is asked for: the pass's schema with each declared unit.

    A field whose items sync as keyed lines is asked by its declaration without
    the line's key and provenance: both belong to the systems that write the
    line, and no source can state them.
    """
    endpoints = ((domain_spec or {}).get("sync") or {}).get("endpoints") or []
    line_keys = {
        child.get("field"): child.get("edgeidentity")
        for endpoint in endpoints
        for child in endpoint.get("childsync") or []
    }
    asked: dict[str, str | dict[str, Any]] = {}
    for name, requested in schema.items():
        declared = (declarations or {}).get(name, ())
        shape = requested
        items = declared[0].get("items") if len(declared) == 1 else None
        if name in line_keys and isinstance(items, Mapping) and items.get("properties"):
            kept = [
                prop
                for prop in items["properties"]
                if prop.get("name") not in (line_keys[name], ITEM_PROVENANCE)
            ]
            shape = {"type": declared[0]["type"], "items": {**items, "properties": kept}}
        units = {prop.get("unit") for prop in declared}
        unit = units.pop() if len(units) == 1 else None
        if unit:
            shape = {**(shape if isinstance(shape, dict) else {"type": shape}), "unit": unit}
        asked[name] = shape
    return asked


def _planner_unlock_inputs(inference_result: Any, **eligibility: Any) -> dict[str, float]:
    """The planner's corrective input; one seam over `corrective_retrieval`."""
    return planner_unlock_inputs(inference_result, **eligibility)


def _build_pass_request(
    original: EnrichRequest,
    plan: PromptPlan,
    state: ConvergenceState,
    pass_num: int = 1,
    *,
    confidence_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    domain_spec: Mapping[str, Any] | None = None,
    declarations: FieldDeclarations | None = None,
) -> EnrichRequest:
    """Build a pass-specific EnrichRequest from the search plan.

    A partial consumer threshold map is resolved here against the loop's own
    ``confidence_threshold``, so each pass is filtered by the same per-field
    bars the tracker judges readiness by, not by the standalone default.

    What the request states about its subject wins over what a pass found, so
    every pass researches the company the caller named.
    """
    stated = {k: v for k, v in original.entity.items() if v not in (None, "", [], {})}
    enriched_entity = {
        **original.entity,
        **state.known_fields,
        **state.inferred_fields,
        **stated,
    }

    pass_objective = original.objective
    # A caller-supplied schema is the writeback contract (Odoo asks for
    # `street` and must get `street` back). Discovery priority fields are
    # only the fallback for a request that did not name its targets.
    if original.schema_:
        pass_schema = original.schema_
        # The full schema stays the output contract, so a targeted pass tells
        # the provider which of its fields are still unresolved through the
        # objective, the one prompt input build_prompt() puts in front of it.
        focus = [name for name in plan.priority_fields if name in pass_schema]
        if plan.mode == "targeted" and focus:
            pass_objective = (
                f"{original.objective}\n\n"
                f"PRIORITY THIS PASS: these requested fields are still unresolved; "
                f"research them first: {', '.join(focus)}"
            )
    elif plan.priority_fields:
        pass_schema = dict.fromkeys(plan.priority_fields, "string")
    else:
        pass_schema = None

    return EnrichRequest.model_validate(
        {
            "entity": enriched_entity,
            "object_type": original.object_type,
            "schema": pass_schema and _provider_schema(pass_schema, domain_spec, declarations),
            "objective": pass_objective,
            "kb_context": original.kb_context,
            "consensus_threshold": original.consensus_threshold,
            "field_thresholds": resolve_field_thresholds(
                pass_schema or {}, original.field_thresholds, confidence_threshold
            ),
            "max_variations": _pass_variation_cap(original, plan),
            "idempotency_key": None,
        }
    )


def _pass_variation_cap(original: EnrichRequest, plan: PromptPlan) -> int:
    """Variations this pass may run: the plan's budget, never above the caller's.

    A plan budget of 0 is a real 0, not a cue to fall back to the caller's cap.
    """
    return max(min(plan.variation_count, original.max_variations), 0)
