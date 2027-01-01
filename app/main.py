"""
Domain Enrichment API v3.3.0 — Constellation-wired
===================================================
POST /api/v1/enrich         single entity (Salesforce + Odoo)
POST /api/v1/enrich/batch   batch up to 50
GET  /api/v1/health         liveness: health + KB + circuit breaker (always 200)
GET  /api/v1/ready          readiness: 503 while Gate holds no route to this node,
                            the domain spec registry is empty / failed, PostgreSQL
                            is unreachable, or the selected provider has no key
POST /v1/execute            SDK TransportPacket execution surface
(Outcome feedback flows CEG -> Gate -> EIE as a TransportPacket; the
 former POST /v1/outcomes peer ingress was retired 2026-09-02.)

Integration fix applied (PR#22 merge pass):
    GAP-3: converge.configure() called in startup with LoopStateStore,
           ProfileRegistry, domain_specs, kb_resolver, and idem_store.
Domain identity (EIE-IDENT-02 / EIE-IDENT-03, 2026-10-22):
    domain_specs is built from `domains/` by converge.build_domain_spec_registry
    — one spec per tenant, keyed by tenant id == domain spec id == Neo4j
    database name. Native-v3 uses immutable approved YAML as the sole effective
    authority. The same reader supplies scans, handlers, and sync endpoints;
    PostgreSQL stores approval decisions, not a separately replayed live spec.
"""

from __future__ import annotations

import asyncio
import time
from typing import Annotated, Any

import structlog
from constellation_node_sdk import (
    LifecycleHook,
    NodeRegistration,
    NodeRuntimeConfig,
    create_node_app,
    get_runtime_config,
    register_node,
)
from constellation_node_sdk.runtime.handlers import clear_handlers
from fastapi import Depends, Response

from .api.v1.attestation import router as attestation_router
from .api.v1.chassis_endpoint import router as chassis_router
from .api.v1.converge import router as converge_router
from .api.v1.discover import router as discover_router
from .api.v1.fields import router as fields_router
from .core.auth import verify_api_key
from .core.config import Settings, get_settings
from .core.logging_config import setup_logging
from .core.telemetry import setup_telemetry
from .engines.domain_yaml_reader import DomainYamlReader
from .engines.enrichment_orchestrator import breaker, enrich_batch, enrich_entity
from .engines.orchestration_layer import register as register_orchestration
from .middleware.gate_ingress import install_gate_only_ingress
from .middleware.rate_limiter import RateLimitMiddleware, mark_handler_runs
from .models.schemas import (
    BatchEnrichRequest,
    BatchEnrichResponse,
    EnrichRequest,
    EnrichResponse,
    HealthCheckResponse,
    ReadinessResponse,
)
from .score.score_api import router as score_router
from .services.idempotency import IdempotencyStore, api_key_scope
from .services.kb_resolver import KBResolver
from .services.readiness import unready_reasons
from .services.request_deadline import CANONICAL_CONVERGE_BUDGET_SECONDS

logger = structlog.get_logger("main")

_kb: KBResolver | None = None
_idem: IdempotencyStore | None = None
# Gate registration outcome (TASK-003): None = not attempted/disabled,
# True = accepted, False = rejected or errored (non-fatal).
_gate_registered: bool | None = None
# Domain spec registry outcome (EIE-IDENT-02): not_attempted = startup has not
# run, loaded = at least one tenant spec registered, empty = the domains root
# yielded no legal spec, failed = the load itself raised, hydrate_failed = the
# approved revisions could not be read back (EIE-IDENT-03), so at least one
# tenant would be served its rolled-back file revision. `empty`, `failed` and
# `hydrate_failed` degrade readiness. `not_attempted` does not, because uvicorn
# serves no request before the lifespan startup that sets it.
_domain_registry_state: str = "not_attempted"
DOMAIN_REGISTRY_DEGRADED: frozenset[str] = frozenset({"empty", "failed", "hydrate_failed"})


class EnrichmentLifecycle(LifecycleHook):
    """Bridge the existing app startup/shutdown into the SDK runtime."""

    async def startup(self) -> None:
        """Load KB, connect Redis, init persistence, and register SDK handlers."""
        global _kb, _idem, _gate_registered

        settings = get_settings()
        setup_logging(settings.log_level)

        # EIE-005: the contract pack is verified first, inside the lifespan the
        # SDK actually runs; an invalid constitution or attestation stops startup
        # before any resource exists and lifecycle_started stays false.
        from .bootstrap.l9_contract_runtime import enforce_l9_contract_controls

        enforce_l9_contract_controls(app)

        _kb = KBResolver(settings.kb_dir)

        try:
            _idem = IdempotencyStore(settings.redis_url)
            logger.info("redis_connected", url=settings.redis_url)
        except Exception as exc:
            logger.warning("redis_unavailable", error=str(exc))
            _idem = None

        clear_handlers()
        # One reader over `domains/` serves both the converge handlers (rules,
        # hints, version) and the API-side spec registry below, so both start
        # from one effective revision per tenant. Tenant-serving environments
        # require explicit native publication; only unsigned development may
        # read the checked-in legacy templates without an approval receipt.
        domain_reader = DomainYamlReader(
            settings.domains_dir,
            require_published=settings.l9_environment not in {"local", "dev", "test"},
        )
        register_orchestration(
            kb=_kb,
            idem_store=_idem,
            domain_reader=domain_reader,
        )
        from .services.chassis_handlers import register_all_handlers

        register_all_handlers()
        mark_handler_runs()

        # Persistence layer
        from .services import pg_store
        from .services.event_emitter import get_emitter

        pg_store.init_engine(settings.database_url)
        get_emitter(settings)
        logger.info("pg_store_initialized")

        # GAP-3: Converge endpoint dependency injection
        from .api.v1 import converge as converge_module
        from .services.enrichment_profile import ProfileRegistry

        loop_state_store = _build_loop_state_store(_idem)

        domain_specs = _load_domain_registry(domain_reader)

        profile_registry = ProfileRegistry()
        converge_module.configure(
            state_store=loop_state_store,
            profile_registry=profile_registry,
            domain_specs=domain_specs,
            kb_resolver=_kb,
            idem_store=_idem,
        )
        # EIE-IDENT-03: approved spec revisions live in `schema_proposals`;
        # replay them so a restart does not roll a tenant back to its file.
        approved_revisions = await _hydrate_domain_registry()
        logger.info(
            "converge_module_configured",
            profiles=profile_registry.list_profiles(),
            state_backend="redis" if _idem else "memory",
            domains=sorted(domain_specs),
            domain_registry=_domain_registry_state,
            approved_revisions=approved_revisions,
        )

        # Explicit, non-fatal Gate registration. auto_register_with_gate is
        # False, so we register here exactly once per process lifecycle and keep
        # the result authoritative for readiness. The HTTP, the retry loop and
        # the Gate status taxonomy belong to the SDK's register_node(); EIE
        # supplies only the node-specific values.
        if _gate_registered is None:
            _gate_registered = await _register_with_gate(settings)
            logger.info("gate_registration_attempted", result=_gate_registered)

        # Reconcile periodically thereafter. Without this, a Gate that was down
        # at startup (or that restarted and lost its registry) leaves this node
        # serving traffic no route reaches until the process is restarted.
        global _reregistration_task
        _reregistration_task = start_reregistration_loop(settings)
        logger.info(
            "gate_reregistration_loop",
            started=_reregistration_task is not None,
            interval_seconds=settings.l9_gate_reregistration_interval_seconds,
        )

        logger.info("api_started", version="3.3.0")

    async def shutdown(self) -> None:
        global _kb, _idem, _gate_registered, _domain_registry_state

        await stop_reregistration_loop()
        from .engines.handlers import drain_late_side_effects
        from .services.side_effect_coordinator import get_side_effect_coordinator

        await drain_late_side_effects()
        await get_side_effect_coordinator().stop_graph_recovery()
        _domain_registry_state = "not_attempted"
        if _idem:
            await _idem.close()
        from .services import pg_store as _pg

        await _pg.close_engine()
        _kb = None
        _idem = None
        # The Gate SDK exposes no deregister primitive; a stale Gate entry is
        # refreshed via overwrite=true on the next startup registration.
        _gate_registered = None


# EIE's registration semantics. EIE owns these values; the Gate_SDK owns
# validating, rendering, retrying and transporting them. Advertised actions are
# deliberately a subset of NodeRuntimeConfig.allowed_actions: a runtime that
# *permits* an action is not a claim that the node serves it well enough to be
# routed one. The invariant is advertised ⊆ implemented ⊆ runtime_allowed.
NODE_NAME = "enrichment-engine"
NODE_VERSION = "3.3.0"
NODE_TYPE = "enrichment"
NODE_OWNER = "eie"
HEALTH_ENDPOINT = "/api/v1/health"
# EIE-212-F003: the endpoint Kubernetes readiness probes read, and the one Gate
# polls, so a node with no database leaves Gate's rotation. Kept apart from
# HEALTH_ENDPOINT (the container's liveness probe) so an outage takes this pod
# out of rotation without restarting it.
READINESS_ENDPOINT = "/api/v1/ready"
# The enrichment sweep's two consumer actions (docs/contracts/enrichment-sweep.md).
SWEEP_ACTIONS: tuple[str, ...] = ("enrichment-sweep", "enrichment-sweep-results")
# Observed-association ingest (docs/contracts/observed-association-ingest.md).
OBSERVED_ASSOCIATION_INGEST_ACTIONS: tuple[str, ...] = ("observed-association-ingest",)
# Everything EIE can serve. advertised_actions() decides what a given
# deployment actually advertises to Gate.
ADVERTISED_ACTIONS: tuple[str, ...] = (
    "converge",
    "graph-inference-result",
    "enrich",
    "enrich-and-sync",
    *SWEEP_ACTIONS,
    *OBSERVED_ASSOCIATION_INGEST_ACTIONS,
)


def advertised_actions(settings: Settings) -> tuple[str, ...]:
    """What this deployment advertises to Gate.

    The sweep actions are advertised only while the sweep is enabled. Gate
    refuses a registration that names any action it has no canonical owner
    for (GATE-OWN-01), and refuses it whole, converge included. So a
    deployment must not advertise the sweep before its Gate owns those
    actions; with the sweep off (the default) the registration is exactly the
    one Gate already accepts.

    Observed-association ingest follows the same rule under its own flag,
    ``l9_observed_association_ingest_enabled`` (never the sweep's): it is
    advertised only where the deployment's Gate owns the action.
    """
    withheld: set[str] = set()
    if not settings.l9_enrichment_sweep_enabled:
        withheld.update(SWEEP_ACTIONS)
    if not settings.l9_observed_association_ingest_enabled:
        withheld.update(OBSERVED_ASSOCIATION_INGEST_ACTIONS)
    return tuple(a for a in ADVERTISED_ACTIONS if a not in withheld)


# Cluster-internal service address, reached over the container network rather
# than the public internet, and Gate's registration schema accepts both schemes
# for exactly that reason. A deployment terminating TLS between nodes sets
# GATE_INTERNAL_URL explicitly; hard-coding https here would break every node
# that does not. Overridden by settings.gate_internal_url in build_node_registration.
_DEFAULT_INTERNAL_URL = f"http://{NODE_NAME}:8000"  # NOSONAR

# The node cap Gate applies when it bounds a worker attempt
# (min(remaining packet budget, node cap)). It is EIE's own complete-operation
# ceiling expressed in the control plane, so Gate never hands EIE a budget EIE
# would not honour, and never waits on one EIE has already abandoned. Advertising
# the SDK default of 30 s here would reintroduce the split this closure removes.
NODE_TIMEOUT_MS = int(CANONICAL_CONVERGE_BUDGET_SECONDS * 1000)


def build_node_registration(settings: Settings) -> NodeRegistration:
    """EIE's Gate control-plane identity, as an SDK NodeRegistration.

    Values only — no HTTP, no retry loop, no status taxonomy. `owner` is a
    first-class SDK field: Gate resolves the semantic owner of a canonical
    action from `metadata.owner` first, and the SDK renders it there.
    """
    internal_url = (settings.gate_internal_url or _DEFAULT_INTERNAL_URL).strip().rstrip("/")
    return NodeRegistration(
        node_name=NODE_NAME,
        internal_url=internal_url,
        supported_actions=advertised_actions(settings),
        health_endpoint=READINESS_ENDPOINT,
        version=NODE_VERSION,
        node_type=NODE_TYPE,
        owner=NODE_OWNER,
        timeout_ms=NODE_TIMEOUT_MS,
    )


async def _register_with_gate(settings: Settings) -> bool | None:
    """Register this node with Gate via the SDK.

    Returns None when registration is disabled or no gate_url is configured,
    otherwise the SDK's verdict. Registration stays non-fatal to *process*
    startup; readiness, not liveness, is what a False degrades.
    """
    if not settings.gate_registration_enabled or not settings.gate_url:
        return None

    return await register_node(
        gate_url=settings.gate_url,
        registration=build_node_registration(settings),
        admin_token=settings.gate_admin_token,
        overwrite=True,
    )


_reregistration_task: asyncio.Task[None] | None = None


async def _reregistration_loop(settings: Settings, interval_seconds: float) -> None:
    """Re-run registration forever, feeding each verdict into readiness.

    One startup attempt is not enough to keep a node routable: a Gate that was
    unreachable at this node's startup, or that restarted and lost its registry,
    leaves the node serving and unroutable until an operator notices. Each cycle
    is `overwrite=True`, so a successful re-register is idempotent.

    An attempt that raises is swallowed deliberately — the loop is the recovery
    mechanism, so it must outlive the failures it exists to recover from.
    """
    global _gate_registered

    while True:
        await asyncio.sleep(interval_seconds)
        try:
            _gate_registered = await _register_with_gate(settings)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — a failed cycle must not end the loop
            logger.warning("gate_reregistration_failed", error=str(exc))


def start_reregistration_loop(settings: Settings) -> asyncio.Task[None] | None:
    """Start the re-registration loop, or return None when it does not apply.

    Returns None when registration is disabled, no gate_url is configured, or
    the interval is zero — the same three conditions under which a single
    startup registration is also skipped.
    """
    # No float() coercion: Settings declares this field as `float`, so Pydantic
    # has already validated and converted it. The redundant call also tripped
    # semgrep.float-requires-try-except, which cannot tell a validated field
    # from raw user input.
    interval = settings.l9_gate_reregistration_interval_seconds
    if not settings.gate_registration_enabled or not settings.gate_url or interval <= 0:
        return None
    return asyncio.create_task(_reregistration_loop(settings, interval))


async def stop_reregistration_loop() -> None:
    """Cancel the loop and wait for it, so shutdown leaves no pending task."""
    global _reregistration_task

    task = _reregistration_task
    if task is None:
        return
    _reregistration_task = None
    task.cancel()
    # gather(..., return_exceptions=True) rather than catching CancelledError.
    # The catch swallowed the task's cancellation, which is what we want — but
    # it swallowed *our own* cancellation identically, so a shutdown path that
    # was itself cancelled while awaiting here stopped propagating it. gather
    # aggregates the child's CancelledError as a result and still re-raises
    # when the awaiting task is the one being cancelled (SonarQube S7497).
    await asyncio.gather(task, return_exceptions=True)


# PREVIEW-01: `simulate` is not a runtime action. Its demo fixture
# (app/services/simulation_bridge.py) was retired after N14; the SDK runtime refuses a
# `simulate` packet (TransportAuthorizationError) because it is absent here, and
# Gate holds no route for it (Gate PR #29).
RUNTIME_ALLOWED_ACTIONS: tuple[str, ...] = (
    "community-export",
    "converge",
    "discover",
    "enrich",
    "enrich-and-sync",
    "enrichbatch",
    "enrichment-sweep",
    "enrichment-sweep-results",
    "graph-inference-result",
    "observed-association-ingest",
    "schema-proposal",
    "writeback",
)


def _build_runtime_config() -> NodeRuntimeConfig:
    """EIE's SDK runtime configuration.

    The SDK environment contract (`get_runtime_config`: L9_REQUIRE_SIGNATURE,
    L9_SIGNING_KEY / _KEY_ID / _ALGORITHM, L9_VERIFYING_KEYS_JSON,
    L9_ENFORCE_GATE_ONLY_INGRESS, ...) is the base. Building the config from a
    hand-written field list dropped every signing field, so outside `local` the
    SDK preflight rejected startup: Gate-only ingress requires a verified
    signature and none was configured (seam audit 2026-09-02, EIE-DEPLOY-01).
    EIE overrides only what EIE owns -- its identity, its action surface, and
    its attachment policy -- through the validated constructor, never a copy
    that skips validators.
    """
    settings = get_settings()
    base = get_runtime_config()
    environment = base.environment
    return NodeRuntimeConfig(
        **{
            **base.model_dump(),
            "environment": environment,
            "node_name": NODE_NAME,
            "service_name": NODE_NAME,
            "service_version": NODE_VERSION,
            # Local/dev/test run unsigned by default; the SDK forbids dev_mode
            # in staging/prod, where L9_REQUIRE_SIGNATURE must be set.
            "dev_mode": base.dev_mode or environment in {"local", "dev", "test"},
            "gate_url": settings.gate_url or None,
            "allowed_actions": RUNTIME_ALLOWED_ACTIONS,
            "max_attachments": 0,
            "max_packet_bytes": base.max_packet_bytes,
            "max_attachment_size_bytes": 0,
        }
    )


def _load_domain_registry(domain_reader: DomainYamlReader) -> dict[str, dict[str, Any]]:
    """EIE-IDENT-02: build the tenant-keyed spec registry and record its state.

    The registry is the domains root, one spec per tenant. `{}` here meant every
    scan answered "domain not found" and every approval had no spec to land on,
    however many specs were on disk. The recorded state feeds readiness.
    """
    global _domain_registry_state
    from .api.v1 import converge as converge_module

    try:
        domain_specs = converge_module.build_domain_spec_registry(domain_reader)
    except Exception as exc:
        logger.error("domain_registry_load_failed", error=str(exc), exc_info=True)
        _domain_registry_state = "failed"
        return {}
    _domain_registry_state = "loaded" if domain_specs else "empty"
    return domain_specs


async def _hydrate_domain_registry() -> dict[str, int]:
    """EIE-IDENT-03: replay approved revisions onto the registry and record a failure.

    A store that cannot be read leaves at least one tenant at its file-backed
    revision, a rollback of what was approved. The registry state becomes
    `hydrate_failed` and readiness answers 503 rather than serving it as Ready.
    """
    global _domain_registry_state
    from .api.v1 import converge as converge_module

    try:
        return await converge_module.hydrate_approved_revisions()
    except converge_module.SchemaRevisionHydrateError as exc:
        logger.error("domain_registry_hydrate_failed", error=str(exc))
        _domain_registry_state = "hydrate_failed"
        return {}


def _build_loop_state_store(idem: Any) -> Any:
    """The Redis-backed loop-state store, or the in-memory one, never silently.

    Without Redis (``idem`` is None) the in-memory store is the configured
    choice. With Redis, a store that cannot be built is a degradation: it is
    logged with its cause before the in-memory store stands in.
    """
    if idem is None:
        return _fallback_loop_store()
    try:
        from .engines.convergence.loop_state import RedisLoopStateStore

        return RedisLoopStateStore(redis_client=idem.client)
    except Exception as exc:
        logger.warning("loop_state_store_fallback", error=str(exc), exc_info=True)
        return _fallback_loop_store()


def _fallback_loop_store():
    """In-memory LoopStateStore used when Redis is unavailable."""
    from .engines.convergence.loop_state import LoopState, LoopStateStore

    class _InMemory(LoopStateStore):
        __slots__ = ("_data",)

        def __init__(self) -> None:
            super().__init__()
            self._data: dict[str, LoopState] = {}

        async def save(self, state: LoopState) -> None:
            self._data[state.run_id] = state

        async def load(self, run_id: str) -> LoopState | None:
            return self._data.get(run_id)

        async def list_active(self, domain: str | None = None) -> list[LoopState]:
            return [s for s in self._data.values() if domain is None or s.domain == domain]

    return _InMemory()


_runtime_config = _build_runtime_config()
app = create_node_app(
    service_name="enrichment-engine",
    version="3.3.0",
    lifecycle_hook=EnrichmentLifecycle(),
    config=_runtime_config,
    auto_register_with_gate=False,
)

# C-21: the SDK owns /v1/execute; this only refuses non-Gate packets in front of
# it. Installed before the rate limiter so a refused packet is still counted.
install_gate_only_ingress(
    app,
    config=_runtime_config,
    gate_signing_key_ids=get_settings().l9_gate_signing_key_ids,
)
app.add_middleware(RateLimitMiddleware, requests_per_minute=120)
setup_telemetry(app)

app.include_router(attestation_router)
app.include_router(chassis_router)
app.include_router(converge_router)
app.include_router(discover_router)
app.include_router(fields_router)
app.include_router(score_router)


GATE_REGISTRATION_DEGRADED: frozenset[str] = frozenset({"failed", "not_attempted"})


def _gate_registration_state(settings: Settings) -> str:
    """Name the registration state instead of leaving it to be inferred from None.

    EIE-002: `_gate_registered is None` meant both "switched off" and "never
    attempted", and health treated both as success. The second is a node Gate
    holds no route to, which is exactly the condition an operator opens /health
    to discover.
    """
    if not settings.gate_registration_enabled or not settings.gate_url:
        return "disabled"
    if _gate_registered is True:
        return "registered"
    if _gate_registered is False:
        return "failed"
    return "not_attempted"


#: L10-g (H8): why readiness is withheld while the converge graph leg is on.
GRAPH_LEG_GATE_URL_UNSET = "graph_leg_enabled_gate_url_unset"


def _graph_leg_unsendable(settings: Settings) -> str | None:
    """Why the converge graph leg cannot send, or None when it can (lane L10-g, H8).

    The graph leg (``converge_graph_sync_enabled``, default on) sends every
    sync through Gate at ``GATE_URL`` and nowhere else. ``Settings.gate_url``
    defaults to a localhost placeholder, so a deployment that never set
    ``GATE_URL`` used to start Ready with a graph leg that could not send. A
    ``GATE_URL`` the environment did not provide, or one that is blank, is
    unset. With the graph leg off nothing is sent, so nothing is withheld.
    """
    if not settings.converge_graph_sync_enabled:
        return None
    if "gate_url" not in settings.model_fields_set or not settings.gate_url.strip():
        return GRAPH_LEG_GATE_URL_UNSET
    return None


@app.get("/api/v1/health", response_model=HealthCheckResponse)
async def health_check(settings: Annotated[Settings, Depends(get_settings)]):
    kb = _kb or KBResolver("/dev/null")
    registration = _gate_registration_state(settings)
    status = "degraded" if registration in GATE_REGISTRATION_DEGRADED else "ok"
    return HealthCheckResponse(
        status=status,
        gate_registration=registration,
        version="3.3.0",
        kb_loaded=kb.index.is_loaded,
        kb_polymers=len(kb.index.polymers),
        kb_grades=kb.index.total_grades,
        kb_rules=kb.index.total_rules,
        circuit_breaker_state=breaker.state,
        gate_registered=_gate_registered,
    )


@app.get(
    READINESS_ENDPOINT,
    response_model=ReadinessResponse,
    responses={
        503: {
            "model": ReadinessResponse,
            "description": "Not routable, or a dependency the node needs is missing",
        }
    },
)
async def readiness_check(
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
):
    """Readiness is routability and serviceability, as a status code a probe can read.

    EIE-212-F003: health_check above reports `degraded` in JSON and still
    returns 200, so a readinessProbe pointed at it marked an unroutable pod
    Ready. This endpoint answers 503 for exactly the two states health calls
    degraded — registration enabled but `failed` or `not_attempted` — and 200
    for `registered` and `disabled`. The process stays alive either way; only
    the Service stops sending it traffic Gate could not route anyway.

    EIE-IDENT-02: it also answers 503 while the domain spec registry is
    `empty`, `failed` or `hydrate_failed` (see `_domain_registry_state`). A
    routable node with no domain spec can serve no tenant, and one whose
    approved revisions could not be replayed would serve a rolled-back one, so
    neither is Ready.
    `ReadinessResponse` carries no registry field (T5 schema); the state is in
    the status code and the startup log (`converge_module_configured`).

    L10-g (H8): it also answers 503 while the converge graph leg is on and
    ``GATE_URL`` is unset (``_graph_leg_unsendable``), since every graph sync
    would fail. The reason is in the log (``readiness_graph_leg_unsendable``,
    ``reason=graph_leg_enabled_gate_url_unset``), as for the registry state,
    because the response schema is frozen (``additionalProperties: false``).

    It also answers 503 while PostgreSQL cannot be reached or the selected
    provider has no key (``app/services/readiness.py``): the node could finish
    no enrichment. The reasons are in the log (``readiness_dependency_missing``).
    Redis is optional and only logged.
    """
    from .api.v1 import converge as converge_module
    from .services.effective_domain_registry import EffectiveDomainRegistry

    effective_ok = True
    if isinstance(converge_module._domain_specs, EffectiveDomainRegistry):
        try:
            converge_module._domain_specs.verify_all()
        except (ValueError, OSError) as exc:
            logger.error("domain_readiness_integrity_failed", error=str(exc))
            effective_ok = False
    registration = _gate_registration_state(settings)
    graph_leg = _graph_leg_unsendable(settings)
    if graph_leg is not None:
        logger.warning(
            "readiness_graph_leg_unsendable",
            reason=graph_leg,
            fix="set GATE_URL to Gate's address, or set CONVERGE_GRAPH_SYNC_ENABLED=false "
            "where the graph leg is not meant to run",
        )
    missing = await unready_reasons(settings, _idem)
    if missing:
        logger.warning("readiness_dependency_missing", reasons=missing)
    ready = (
        registration not in GATE_REGISTRATION_DEGRADED
        and _domain_registry_state not in DOMAIN_REGISTRY_DEGRADED
        and effective_ok
        and graph_leg is None
        and not missing
    )
    response.status_code = 200 if ready else 503
    return ReadinessResponse(
        ready=ready,
        status="ready" if ready else "not_ready",
        gate_registration=registration,
        version=NODE_VERSION,
    )


@app.post(
    "/api/v1/enrich",
    response_model=EnrichResponse,
)
async def enrich_single(
    request: EnrichRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    api_key: Annotated[str, Depends(verify_api_key)],
):
    # This surface carries no tenant; its one identity is the key verify_api_key
    # authenticated, so that is what owns an idempotency key here (EIE-FIX-001).
    # The scope is named by the configured hash that key was verified against,
    # so the secret itself is never hashed outside verify_api_key.
    return await enrich_entity(
        request, settings, _kb, _idem, idempotency_scope=api_key_scope(settings.api_key_hash)
    )


@app.post(
    "/api/v1/enrich/batch",
    response_model=BatchEnrichResponse,
)
async def enrich_batch_endpoint(
    request: BatchEnrichRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    api_key: Annotated[str, Depends(verify_api_key)],
):
    start = time.monotonic()
    results = await enrich_batch(
        request.entities,
        settings,
        _kb,
        _idem,
        idempotency_scope=api_key_scope(settings.api_key_hash),
    )
    elapsed = int((time.monotonic() - start) * 1000)
    succeeded = sum(1 for r in results if r.state == "completed")
    failed = sum(1 for r in results if r.state == "failed")
    tokens = sum(r.tokens_used for r in results)
    return BatchEnrichResponse(
        results=results,
        total=len(results),
        succeeded=succeeded,
        failed=failed,
        total_processing_time_ms=elapsed,
        total_tokens_used=tokens,
    )
