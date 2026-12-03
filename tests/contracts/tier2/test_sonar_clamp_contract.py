"""S10a: the operator spend clamp on Perplexity requests (D11).

Two optional settings pin every outbound Perplexity request to one model and one
search context size. Every test here uses a transport fake in place of the
Perplexity SDK client: no network, no paid call.

Spec: docs/campaigns/eie-capability-realization-12-02-26/lanes/S10A_SONAR_CLAMP.md
"""

from __future__ import annotations

import ast
import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
import structlog
from pydantic import ValidationError

from app.core.config import Settings
from app.core.sonar_clamp import (
    SONAR_CONTEXT_SIZES,
    SONAR_MODEL_IDS,
    SonarClamp,
    clamp_from,
    clamp_payload,
)
from app.engines import convergence_controller as controller
from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.enrichment_orchestrator import enrich_entity
from app.engines.field_classifier import FieldDifficulty
from app.engines.search_optimizer import (
    CONTEXT_COST_MULTIPLIER,
    MODEL_COST_PER_1K,
    EntitySignals,
    SearchContextSize,
    SonarConfig,
    SonarModel,
    clamp_sonar_config,
    clamped_rate_per_1k,
    estimate_call_cost,
    resolve,
)
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services import perplexity_client, simulation_bridge
from app.services.enrichment.sources.base import SourceConfig
from app.services.enrichment.sources.perplexity_adapter import PerplexitySonarSource
from app.services.enrichment.waterfall_engine import WaterfallEngine
from app.services.prompt_builder import build_prompt

ROOT = Path(__file__).resolve().parents[3]
PINNED = SonarClamp(model="sonar", context="low")


# ── The transport fake: stands in for the Perplexity SDK client ───────────────


class _FakeSonarClient:
    """Records every `chat.completions.create(**payload)`; makes no network call."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def with_options(self, **_options: Any) -> _FakeSonarClient:
        return self

    def _create(self, **payload: Any) -> SimpleNamespace:
        self.calls.append(payload)
        reply = json.dumps({"confidence": 0.9, "fields": {"f": "v"}})
        return SimpleNamespace(
            usage=SimpleNamespace(total_tokens=10),
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
            model=payload.get("model", ""),
            citations=[],
            search_results=[],
        )


def _settings(model: str | None = None, context: str | None = None) -> Settings:
    return Settings(
        perplexity_api_key="test-key",
        l9_sonar_model_clamp=model,
        l9_sonar_context_clamp=context,
    )


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeSonarClient]:
    fake = _FakeSonarClient()
    monkeypatch.setattr(perplexity_client, "_get_client", lambda _key: fake)
    yield fake


def _use(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> Settings:
    """Make `settings` the process-wide settings the transport reads."""
    monkeypatch.setattr(perplexity_client, "get_settings", lambda: settings)
    return settings


# ── Representative resolved configs: discovery, obscure, reasoning, trivial ───

_SIGNALS = EntitySignals(null_count=3, known_count=2, allocated_tokens=20000)
_AMBIGUOUS_TWO = {"f", "g"}


def _config(kind: str) -> SonarConfig:
    if kind == "discovery":
        return resolve("discovery", ["f"], _SIGNALS, {"f": FieldDifficulty.FINDABLE})
    if kind == "obscure":
        return resolve("targeted", ["f"], _SIGNALS, {"f": FieldDifficulty.OBSCURE})
    if kind == "reasoning":
        return resolve(
            "targeted",
            ["f", "g"],
            _SIGNALS,
            {"f": FieldDifficulty.FINDABLE, "g": FieldDifficulty.FINDABLE},
            ambiguous_fields=_AMBIGUOUS_TWO,
        )
    return resolve("verification", ["f"], _SIGNALS, {"f": FieldDifficulty.TRIVIAL})


CASES = ("discovery", "obscure", "reasoning", "trivial")
EXPECTED_UNCLAMPED: dict[str, tuple[SonarModel, SearchContextSize]] = {
    "discovery": (SonarModel.SONAR_PRO, SearchContextSize.HIGH),
    "obscure": (SonarModel.SONAR_PRO, SearchContextSize.HIGH),
    "reasoning": (SonarModel.SONAR_REASONING, SearchContextSize.MEDIUM),
    "trivial": (SonarModel.SONAR, SearchContextSize.LOW),
}


def test_the_four_representative_cases_really_are_those_cases() -> None:
    for kind in CASES:
        config = _config(kind)
        assert (config.model, config.search_context_size) == EXPECTED_UNCLAMPED[kind], kind
    assert _config("reasoning").reasoning_effort is not None


class _KB:
    def resolve(self, **_kwargs: Any) -> dict[str, Any]:
        return {"content_hash": "h", "fragment_ids": [], "kb_files": [], "context_text": ""}


def _enrich(settings: Settings, config: SonarConfig | None) -> None:
    request = EnrichRequest(
        entity={"name": "Acme"},
        object_type="Account",
        objective="clamp",
        schema={"f": "string"},
    )
    asyncio.run(
        enrich_entity(request, settings, _KB(), None, sonar_config=config, authorized_variations=1)
    )


def _expected_unclamped_payload(config: SonarConfig) -> dict[str, Any]:
    """What the orchestrator has always sent for `config`, built independently."""
    api = config.to_api_params()
    payload = build_prompt(
        entity={"name": "Acme"},
        object_type="Account",
        objective="clamp",
        target_schema={"f": "string"},
        kb_context_text="",
        model=config.model.value,
        sonar_config=config,
    )
    payload["model"] = api["model"]
    payload["temperature"] = api["temperature"]
    payload["max_tokens"] = api["max_tokens"]
    payload["web_search_options"] = api["web_search_options"]
    for key in ("response_format", "search_recency_filter", "search_domain_filter", "search_mode"):
        if key in api:
            payload[key] = api[key]
    return payload


# (a) clamps unset: byte-identical to today ───────────────────────────────────


@pytest.mark.parametrize("kind", CASES)
def test_a_unset_clamps_send_the_same_payload_as_before(
    kind: str, transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _use(monkeypatch, _settings())
    config = _config(kind)
    _enrich(settings, config)
    (sent,) = transport.calls
    expected = _expected_unclamped_payload(config)
    assert json.dumps(sent, sort_keys=True) == json.dumps(expected, sort_keys=True)
    assert sent["model"] == EXPECTED_UNCLAMPED[kind][0].value


def test_a_unset_clamps_change_no_payload_at_the_pure_layer() -> None:
    payload = {"model": "sonar-pro", "web_search_options": {"search_context_size": "high"}}
    assert clamp_payload(payload, SonarClamp()) == payload
    assert not SonarClamp().active


def test_a_unset_settings_fallback_path_is_unchanged(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _use(monkeypatch, _settings())
    _enrich(settings, None)
    (sent,) = transport.calls
    assert sent["model"] == settings.perplexity_model
    assert "web_search_options" not in sent


# (b) clamps sonar + low: every request is pinned ──────────────────────────────


def _assert_pinned(call: dict[str, Any]) -> None:
    assert call["model"] == "sonar"
    assert call["web_search_options"]["search_context_size"] == "low"
    assert "reasoning_effort" not in call


@pytest.mark.parametrize("kind", CASES)
def test_b_clamped_requests_send_sonar_and_low_with_no_reasoning_effort(
    kind: str, transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _use(monkeypatch, _settings("sonar", "low"))
    _enrich(settings, _config(kind))
    (sent,) = transport.calls
    _assert_pinned(sent)


def test_b_clamped_settings_fallback_path_is_pinned_too(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _use(monkeypatch, _settings("sonar", "low"))
    assert settings.perplexity_model == "sonar-reasoning"
    _enrich(settings, None)
    (sent,) = transport.calls
    _assert_pinned(sent)


def test_b_a_model_clamp_alone_leaves_the_context_and_a_context_clamp_alone_the_model(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config("discovery")
    _enrich(_use(monkeypatch, _settings(model="sonar")), config)
    _enrich(_use(monkeypatch, _settings(context="low")), config)
    model_only, context_only = transport.calls
    assert model_only["model"] == "sonar"
    assert model_only["web_search_options"]["search_context_size"] == "high"
    assert context_only["model"] == "sonar-pro"
    assert context_only["web_search_options"]["search_context_size"] == "low"


def test_b_the_effective_model_and_context_are_logged_per_request(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _use(monkeypatch, _settings("sonar", "low"))
    with structlog.testing.capture_logs() as logs:
        _enrich(settings, _config("reasoning"))
    effective = [e for e in logs if e.get("event") == "perplexity_request_effective"]
    assert [(e["model"], e["search_context_size"], e["clamped"]) for e in effective] == [
        ("sonar", "low", True)
    ]


# (c) a clamp outside the enum refuses at settings load ────────────────────────


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("l9_sonar_model_clamp", "gpt-4"),
        ("l9_sonar_model_clamp", "Sonar"),
        ("l9_sonar_model_clamp", ""),
        ("l9_sonar_context_clamp", "huge"),
        ("l9_sonar_context_clamp", "LOW"),
        ("l9_sonar_context_clamp", ""),
    ],
)
def test_c_a_clamp_outside_the_enum_refuses_at_load(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_c_clamps_default_to_none_and_accept_every_enum_member() -> None:
    default = Settings()
    assert (default.l9_sonar_model_clamp, default.l9_sonar_context_clamp) == (None, None)
    for model in SONAR_MODEL_IDS:
        assert Settings(l9_sonar_model_clamp=model).l9_sonar_model_clamp == model
    for context in SONAR_CONTEXT_SIZES:
        assert Settings(l9_sonar_context_clamp=context).l9_sonar_context_clamp == context


def test_c_the_clamps_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("L9_SONAR_MODEL_CLAMP", "sonar")
    monkeypatch.setenv("L9_SONAR_CONTEXT_CLAMP", "low")
    loaded = Settings()
    assert (loaded.l9_sonar_model_clamp, loaded.l9_sonar_context_clamp) == ("sonar", "low")
    monkeypatch.setenv("L9_SONAR_CONTEXT_CLAMP", "huge")
    with pytest.raises(ValidationError):
        Settings()


def test_c_the_allowed_values_are_exactly_the_optimizers_enums() -> None:
    assert {m.value for m in SonarModel} == SONAR_MODEL_IDS
    assert {c.value for c in SearchContextSize} == SONAR_CONTEXT_SIZES


def test_c_a_stand_in_settings_object_never_pins_a_request() -> None:
    assert not clamp_from(MagicMock()).active
    assert not clamp_from(SimpleNamespace()).active
    assert not clamp_from(
        SimpleNamespace(l9_sonar_model_clamp="gpt-4", l9_sonar_context_clamp="huge")
    ).active


# (d) cost estimates price the clamped model and context ───────────────────────


@pytest.mark.parametrize("kind", CASES)
def test_d_the_cost_estimate_uses_the_sonar_rate_and_the_low_multiplier(kind: str) -> None:
    base = _config(kind)
    clamped = clamp_sonar_config(base, PINNED)
    assert (clamped.model, clamped.search_context_size) == (SonarModel.SONAR, SearchContextSize.LOW)
    assert clamped.reasoning_effort is None
    assert clamped.estimated_cost_per_call == estimate_call_cost(
        SonarModel.SONAR, SearchContextSize.LOW, base.max_tokens, base.variations
    )
    per_var_tokens = base.max_tokens * 1.5
    by_hand = round(
        (per_var_tokens / 1000) * 0.0005 * 0.6 * base.variations,
        5,
    )
    assert clamped.estimated_cost_per_call == by_hand
    assert clamped.estimated_cost_per_call <= base.estimated_cost_per_call
    assert base.model == EXPECTED_UNCLAMPED[kind][0]  # the input is never mutated


def test_d_an_unset_clamp_returns_the_config_unchanged() -> None:
    config = _config("discovery")
    assert clamp_sonar_config(config, SonarClamp()) is config


def test_d_the_tracker_rate_is_the_clamped_model_times_the_clamped_context() -> None:
    expected = MODEL_COST_PER_1K[SonarModel.SONAR] * CONTEXT_COST_MULTIPLIER[SearchContextSize.LOW]
    assert clamped_rate_per_1k(PINNED, "sonar-reasoning") == expected
    assert controller._rate_from_sonar_config(clamp_sonar_config(_config("reasoning"), PINNED)) == (
        expected
    )
    assert clamped_rate_per_1k(SonarClamp(), "sonar-reasoning") is None
    # A context-only clamp prices the settings model at that context.
    assert (
        clamped_rate_per_1k(SonarClamp(context="low"), "sonar-pro")
        == MODEL_COST_PER_1K[SonarModel.SONAR_PRO] * CONTEXT_COST_MULTIPLIER[SearchContextSize.LOW]
    )


def _run_loop_and_read_the_tracker(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, domain_spec: dict[str, Any] | None
) -> float:
    seen: list[Any] = []
    real = controller.CostTracker

    def _capture(*args: Any, **kwargs: Any) -> Any:
        tracker = real(*args, **kwargs)
        seen.append(tracker)
        return tracker

    monkeypatch.setattr(controller, "CostTracker", _capture)
    controller._classification_cache.clear()

    async def _enricher(*_a: Any, **_k: Any) -> EnrichResponse:
        return EnrichResponse(fields={"f": "v"}, confidence=0.95, tokens_used=100)

    request = EnrichRequest(entity={"name": "Acme"}, object_type="Account", objective="clamp")
    asyncio.run(
        controller.run_convergence_loop(
            request,
            settings,
            MagicMock(),
            None,
            enricher=_enricher,
            domain_spec=domain_spec,
            convergence_config=ConvergenceConfig(max_passes=2),
        )
    )
    (tracker,) = seen
    return tracker._rate_per_1k


_SPEC = {
    "domain": "clamp",
    "ontology": {
        "nodes": {"Co": {"properties": {"name": {"type": "string"}, "f": {"type": "string"}}}}
    },
}


@pytest.mark.parametrize("with_spec", [False, True], ids=["settings_fallback", "sonar_config_path"])
def test_d_the_loop_prices_the_clamped_request_on_both_paths(
    with_spec: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings("sonar", "low")
    rate = _run_loop_and_read_the_tracker(settings, monkeypatch, _SPEC if with_spec else None)
    assert (
        rate == MODEL_COST_PER_1K[SonarModel.SONAR] * CONTEXT_COST_MULTIPLIER[SearchContextSize.LOW]
    )


def test_d_an_unset_clamp_leaves_the_loops_cost_rate_as_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.engines.convergence.cost_tracker import DEFAULT_RATE_PER_1K

    assert _run_loop_and_read_the_tracker(_settings(), monkeypatch, None) == DEFAULT_RATE_PER_1K


# (e) every Perplexity egress goes through the one choke point ─────────────────


def test_e_the_orchestrator_egress_is_covered() -> None:
    """Covered by the (b) tests above: `enrich_entity` on the sonar_config and fallback paths."""


def test_e_the_perplexity_source_adapter_egress_is_pinned(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _settings("sonar", "low"))
    source = PerplexitySonarSource(
        config=SourceConfig(name="perplexity_sonar", enabled=True, api_key="test-key"),
        breaker=None,
    )
    asyncio.run(source.enrich("company", {"entity_name": "Acme"}))
    assert transport.calls
    for call in transport.calls:
        _assert_pinned(call)


def test_e_the_waterfall_consensus_egress_is_pinned(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _settings("sonar", "low"))
    engine = WaterfallEngine(perplexity_api_key="test-key")
    asyncio.run(engine.enrich_with_consensus("company", {"entity_name": "Acme"}, max_variations=3))
    assert len(transport.calls) == 3
    for call in transport.calls:
        _assert_pinned(call)


def test_e_the_simulation_bridge_egress_is_pinned(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _settings("sonar-pro", "high"))
    asyncio.run(
        simulation_bridge._sonar_entity_for_name("Acme Plastics", 0, {"f": "string"}, "test-key")
    )
    (sent,) = transport.calls
    assert sent["model"] == "sonar-pro"
    assert sent["web_search_options"]["search_context_size"] == "high"


def test_e_unclamped_egress_keeps_each_callers_own_model(
    transport: _FakeSonarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _settings())
    asyncio.run(
        simulation_bridge._sonar_entity_for_name("Acme Plastics", 0, {"f": "string"}, "test-key")
    )
    (sent,) = transport.calls
    assert sent["model"] == simulation_bridge._SONAR_SIMULATION_MODEL
    assert "web_search_options" not in sent


def _sdk_egress_modules() -> set[str]:
    """Modules under app/ that import the Perplexity SDK or call `chat.completions`."""
    found: set[str] = set()
    for path in (ROOT / "app").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and (node.module or "").split(".")[0] == "perplexity"
            ):
                found.add(path.relative_to(ROOT).as_posix())
            if isinstance(node, ast.Import) and any(
                alias.name.split(".")[0] == "perplexity" for alias in node.names
            ):
                found.add(path.relative_to(ROOT).as_posix())
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "completions"
                and isinstance(node.value, ast.Attribute)
                and node.value.attr == "chat"
            ):
                found.add(path.relative_to(ROOT).as_posix())
    return found


def test_e_nothing_else_reaches_the_perplexity_sdk() -> None:
    """A new egress that bypasses `query_perplexity` would bypass the clamp; refuse it here."""
    assert _sdk_egress_modules() == {"app/services/perplexity_client.py"}


def test_e_every_caller_of_the_transport_is_a_known_one() -> None:
    """Real call sites of `query_perplexity` (docstring mentions do not count)."""
    callers: set[str] = set()
    for path in (ROOT / "app").rglob("*.py"):
        if path.name == "perplexity_client.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            target = node.func
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            if name == "query_perplexity":
                callers.add(path.relative_to(ROOT).as_posix())
    assert callers == {
        "app/engines/enrichment_orchestrator.py",
        "app/services/enrichment/sources/perplexity_adapter.py",
        "app/services/enrichment/waterfall_engine.py",
        "app/services/simulation_bridge.py",
    }


def test_e_the_clamp_does_not_mutate_the_callers_payload() -> None:
    payload = {"model": "sonar-pro", "reasoning_effort": "high"}
    pinned = clamp_payload(payload, PINNED)
    assert payload == {"model": "sonar-pro", "reasoning_effort": "high"}
    assert pinned["model"] == "sonar"
    assert "reasoning_effort" not in pinned
