"""Per-request graph-only toggle and cost attribution (lane L10-e, M-L10-GO (2)).

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-e-graph-only-toggle.md.

``graph_only_targets: bool`` on converge v1 (``EnrichRequest``) and v2
(``converge_request_v2``):

- OFF and absent: no planned target is a property declared ``graphonly: true``
  (``spec_types.graph_only_properties``, L10-d); no tokens are attributed to
  graph-only targets.
- ON: graph-only targets are planned; a pass carrying both target sets splits
  its tokens in proportion and says ``attribution: "proportional"``.
- A non-boolean value is refused with a field error (v1) or ``invalid_request``
  (v2).
- CRM-mapped fields are enriched exactly as before in both modes; the answer's
  fields stay a subset of the request's ``schema`` (converge contract v1).

The run records the effective toggle and its tokens by target set in
``feature_vector["cost_attribution"]``, which the durable result persists.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.core.config import Settings
from app.engines import convergence_controller
from app.engines.converge_request_v2 import (
    REQUEST_CONTRACT_V2,
    ConvergeRequestRefusedError,
    resolve_converge_request_v2,
)
from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichRequest, EnrichResponse

pytestmark = pytest.mark.unit

_UNSET = object()
TOKENS_PER_PASS = 300

# A generic domain: two CRM-mapped properties and two graph-only ones.
SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Account",
                "properties": [
                    {"name": "name", "type": "string"},
                    {"name": "city", "type": "string"},
                    {"name": "segment_score", "type": "float", "graphonly": True},
                    {"name": "peer_cluster", "type": "string", "graphonly": True},
                ],
            }
        ]
    }
}
VALUES: dict[str, Any] = {
    "name": "Acme",
    "city": "Lyon",
    "segment_score": 0.42,
    "peer_cluster": "c-7",
}
GRAPH_ONLY = {"segment_score", "peer_cluster"}


def _spec_without_graphonly() -> dict[str, Any]:
    spec = copy.deepcopy(SPEC)
    for prop in spec["ontology"]["nodes"][0]["properties"]:
        prop.pop("graphonly", None)
    return spec


def _request(schema: list[str] | None, toggle: Any = _UNSET) -> EnrichRequest:
    body: dict[str, Any] = {
        "entity": {"id": "acct-1"},
        "object_type": "account",
        "objective": "probe",
    }
    if schema is not None:
        body["schema"] = dict.fromkeys(schema, "string")
    if toggle is not _UNSET:
        body["graph_only_targets"] = toggle
    return EnrichRequest.model_validate(body)


async def _converge(
    request: EnrichRequest,
    spec: dict[str, Any] | None = None,
    max_passes: int = 2,
    domain_hints: dict[str, Any] | None = None,
) -> tuple[EnrichResponse, list[list[str]]]:
    """Run the loop with a provider that answers every field it is asked for."""
    planned: list[list[str]] = []

    async def enricher(pass_request: EnrichRequest, *_args: Any, **_kwargs: Any) -> EnrichResponse:
        asked = [n for n in (pass_request.schema_ or {}) if n != "confidence"]
        planned.append(asked)
        return EnrichResponse(
            state="completed",
            fields={n: VALUES[n] for n in asked if n in VALUES},
            confidence=0.5,
            tokens_used=TOKENS_PER_PASS,
        )

    response = await convergence_controller.run_convergence_loop(
        request=request,
        settings=Settings(l9_environment="test"),
        kb_resolver=None,
        enricher=enricher,
        domain_spec=SPEC if spec is None else spec,
        domain_hints=domain_hints,
        node_label="Account",
        convergence_config=ConvergenceConfig(max_passes=max_passes),
    )
    return response, planned


def _attribution(response: EnrichResponse) -> dict[str, Any]:
    assert response.feature_vector is not None
    attribution: dict[str, Any] = response.feature_vector["cost_attribution"]
    return attribution


# ── Request key: v1 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("toggle", "effective"), [(True, True), (False, False)])
def test_a_boolean_toggle_is_accepted(toggle: bool, effective: bool) -> None:
    request = _request(["name"], toggle)
    assert request.graph_only_targets is toggle
    assert request.graph_only_targets_enabled() is effective


def test_an_absent_toggle_resolves_off() -> None:
    request = _request(["name"])
    assert request.graph_only_targets is None
    assert request.graph_only_targets_enabled() is False


@pytest.mark.parametrize("value", ["true", "false", 1, 0, None, [], {}])
def test_a_non_boolean_toggle_is_a_field_error(value: Any) -> None:
    with pytest.raises(ValidationError) as excinfo:
        _request(["name"], value)
    errors = excinfo.value.errors()
    assert errors and all(error["loc"][0] == "graph_only_targets" for error in errors)


# ── Request key: v2 ─────────────────────────────────────────────────────────

DOMAINS = Path(__file__).resolve().parents[2] / "domains"
PLASTICOS = yaml.safe_load((DOMAINS / "plasticos/spec.yaml").read_bytes())


def _v2_body(**extra: Any) -> dict[str, Any]:
    return {
        "contract": REQUEST_CONTRACT_V2,
        "cartridge": {"id": "plasticos", "version": PLASTICOS["version"]},
        "node": "Facility",
        "targets": [{"field": "contamination_tolerance"}],
        "entity": {"id": "res.partner:55"},
        "object_type": "res.partner",
        "objective": "probe",
        **extra,
    }


@pytest.mark.parametrize("toggle", [True, False])
def test_v2_carries_a_boolean_toggle_into_the_resolved_body(toggle: bool) -> None:
    resolved = resolve_converge_request_v2(
        "plasticos", _v2_body(graph_only_targets=toggle), DomainYamlReader(DOMAINS)
    )
    assert resolved is not None
    assert resolved.body["graph_only_targets"] is toggle
    assert EnrichRequest.model_validate(resolved.body).graph_only_targets_enabled() is toggle


def test_v2_without_the_toggle_resolves_off() -> None:
    resolved = resolve_converge_request_v2("plasticos", _v2_body(), DomainYamlReader(DOMAINS))
    assert resolved is not None
    assert "graph_only_targets" not in resolved.body
    assert EnrichRequest.model_validate(resolved.body).graph_only_targets_enabled() is False


@pytest.mark.parametrize("value", ["true", 1, None, []])
def test_v2_refuses_a_non_boolean_toggle(value: Any) -> None:
    with pytest.raises(ConvergeRequestRefusedError) as excinfo:
        resolve_converge_request_v2(
            "plasticos", _v2_body(graph_only_targets=value), DomainYamlReader(DOMAINS)
        )
    assert excinfo.value.code == "invalid_request"
    assert "graph_only_targets" in str(excinfo.value)


# ── Planning ────────────────────────────────────────────────────────────────

MIXED = ["name", "city", "segment_score"]


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [False, _UNSET], ids=["off", "absent"])
async def test_off_and_absent_plan_no_graph_only_target(toggle: Any) -> None:
    response, planned = await _converge(_request(MIXED, toggle))

    assert planned, "the CRM targets are still planned"
    assert all(not GRAPH_ONLY & set(asked) for asked in planned)
    assert all(set(asked) == {"name", "city"} for asked in planned)
    assert not GRAPH_ONLY & set(response.fields)
    assert _attribution(response) == {
        "graph_only_targets": False,
        "tokens_crm_targets": response.tokens_used,
        "tokens_graph_only_targets": 0,
        "attribution": "target_set",
    }


@pytest.mark.asyncio
async def test_absent_behaves_exactly_as_off() -> None:
    off, off_planned = await _converge(_request(MIXED, False))
    absent, absent_planned = await _converge(_request(MIXED))
    assert absent_planned == off_planned
    assert absent.fields == off.fields
    assert _attribution(absent) == _attribution(off)


@pytest.mark.asyncio
async def test_on_plans_graph_only_targets_and_splits_tokens_in_proportion() -> None:
    response, planned = await _converge(_request(MIXED, True))

    assert planned and all(set(asked) == set(MIXED) for asked in planned)
    assert response.fields["segment_score"] == VALUES["segment_score"]
    # Each pass carried two CRM targets and one graph-only target.
    passes = len(planned)
    assert _attribution(response) == {
        "graph_only_targets": True,
        "tokens_crm_targets": passes * 200,
        "tokens_graph_only_targets": passes * 100,
        "attribution": "proportional",
    }
    assert response.tokens_used == passes * TOKENS_PER_PASS


@pytest.mark.asyncio
async def test_on_with_only_graph_only_targets_attributes_all_tokens_to_them() -> None:
    response, planned = await _converge(_request(["segment_score", "peer_cluster"], True))

    assert planned
    attribution = _attribution(response)
    assert attribution["tokens_crm_targets"] == 0
    assert attribution["tokens_graph_only_targets"] == response.tokens_used > 0
    assert attribution["attribution"] == "target_set"


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [False, _UNSET], ids=["off", "absent"])
async def test_off_with_only_graph_only_targets_plans_and_spends_nothing(toggle: Any) -> None:
    """Nothing the request named can be served under its own toggle: a bounded failure."""
    response, planned = await _converge(_request(["segment_score", "peer_cluster"], toggle))

    assert planned == []
    assert response.convergence_reason == convergence_controller.NO_TARGETS_PLANNED
    assert response.state == "failed"
    assert response.failure_reason == convergence_controller.NO_TARGETS_PLANNED
    assert response.tokens_used == 0
    assert response.fields == {}
    assert _attribution(response)["tokens_graph_only_targets"] == 0


@pytest.mark.asyncio
async def test_off_keeps_graph_only_out_of_field_thresholds_used_for_planning() -> None:
    request = _request(MIXED, False).model_copy(
        update={"field_thresholds": {"name": 0.4, "segment_score": 0.4}}
    )
    response, planned = await _converge(request)
    assert all("segment_score" not in asked for asked in planned)
    assert "segment_score" not in response.fields


# ── CRM-mapped fields unchanged ─────────────────────────────────────────────

CRM = ["name", "city"]


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [True, False, _UNSET], ids=["on", "off", "absent"])
async def test_crm_fields_are_enriched_exactly_as_before(toggle: Any) -> None:
    """A CRM-only request plans, answers and spends exactly as on a spec with no marker."""
    before, before_planned = await _converge(_request(CRM), spec=_spec_without_graphonly())
    after, after_planned = await _converge(_request(CRM, toggle))

    assert after_planned == before_planned
    assert after.fields == before.fields
    assert after.tokens_used == before.tokens_used
    assert after.state == before.state
    assert after.convergence_reason == before.convergence_reason
    assert _attribution(after)["tokens_crm_targets"] == after.tokens_used
    assert _attribution(after)["tokens_graph_only_targets"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [True, False], ids=["on", "off"])
async def test_answer_fields_stay_within_the_request_schema(toggle: bool) -> None:
    response, _ = await _converge(_request(MIXED, toggle))
    assert set(response.fields) <= set(MIXED)


# ── Attribution rule ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("tokens", "schema", "expected"),
    [
        (300, ["name", "city"], (300, 0, "target_set")),
        (300, ["segment_score"], (0, 300, "target_set")),
        (300, ["name", "city", "segment_score"], (200, 100, "proportional")),
        (100, ["name", "city", "segment_score"], (67, 33, "proportional")),
        (7, ["name", "segment_score"], (4, 3, "proportional")),
        (300, None, (300, 0, "target_set")),
    ],
)
def test_a_pass_splits_its_tokens_by_target_set(
    tokens: int, schema: list[str] | None, expected: tuple[int, int, str]
) -> None:
    split = convergence_controller._attribute_tokens(
        tokens, _request(schema), frozenset(GRAPH_ONLY)
    )
    assert split == expected
    assert split[0] + split[1] == tokens


# ── Schema-free requests and no domain ──────────────────────────────────────


def _schema_free(entity: dict[str, Any], toggle: Any = _UNSET) -> EnrichRequest:
    body: dict[str, Any] = {"entity": entity, "object_type": "account", "objective": "probe"}
    if toggle is not _UNSET:
        body["graph_only_targets"] = toggle
    return EnrichRequest.model_validate(body)


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [False, _UNSET], ids=["off", "absent"])
async def test_off_drops_graph_only_gaps_from_a_schema_free_plan(toggle: Any) -> None:
    entity = {"id": "acct-1", "city": None, "segment_score": None}
    response, planned = await _converge(_schema_free(entity, toggle))

    assert planned and all("city" in asked for asked in planned)
    assert all(not GRAPH_ONLY & set(asked) for asked in planned)
    assert _attribution(response)["tokens_graph_only_targets"] == 0


@pytest.mark.asyncio
async def test_on_plans_graph_only_gaps_of_a_schema_free_request() -> None:
    entity = {"id": "acct-1", "city": None, "segment_score": None}
    response, planned = await _converge(_schema_free(entity, True))

    assert planned and all("segment_score" in asked for asked in planned)
    assert _attribution(response)["attribution"] == "proportional"
    assert _attribution(response)["tokens_graph_only_targets"] > 0


@pytest.mark.asyncio
async def test_off_never_targets_graph_only_gaps_of_a_schema_free_request() -> None:
    """The planner never sees them, so no pass stops after leasing graph returns."""
    response, planned = await _converge(_schema_free({"segment_score": None, "peer_cluster": None}))

    assert all(not GRAPH_ONLY & set(asked) for asked in planned)
    assert response.convergence_reason != convergence_controller.NO_TARGETS_PLANNED
    assert _attribution(response)["tokens_graph_only_targets"] == 0


# Eleven graph-only properties hinted first: more than the planner's ten targets.
CROWD = [f"g{i}" for i in range(11)]
CROWD_SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Account",
                "properties": [
                    {"name": "city", "type": "string"},
                    *({"name": name, "type": "string", "graphonly": True} for name in CROWD),
                ],
            }
        ]
    }
}


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [False, _UNSET], ids=["off", "absent"])
async def test_graph_only_hints_cannot_crowd_eligible_gaps_out_of_the_plan(toggle: Any) -> None:
    response, planned = await _converge(
        _schema_free({"id": "acct-1", "city": None}, toggle),
        spec=CROWD_SPEC,
        domain_hints={"priority_fields": CROWD},
    )

    assert planned and all("city" in asked for asked in planned)
    assert all(not set(CROWD) & set(asked) for asked in planned)
    assert _attribution(response)["tokens_graph_only_targets"] == 0


@pytest.mark.asyncio
async def test_on_plans_hinted_graph_only_targets() -> None:
    _, planned = await _converge(
        _schema_free({"id": "acct-1", "city": None}, True),
        spec=CROWD_SPEC,
        domain_hints={"priority_fields": CROWD},
    )
    assert planned and set(CROWD) & set(planned[0])


# ── Wire shape ──────────────────────────────────────────────────────────────


def test_an_absent_toggle_leaves_the_request_dump_and_fingerprint_unchanged() -> None:
    """Keyed /enrich replay fingerprints model_dump: absence must add nothing to it."""
    from app.services.idempotency import request_fingerprint

    request = _request(["name"])
    dump = request.model_dump(mode="json", exclude={"idempotency_key"})
    assert "graph_only_targets" not in dump
    assert set(request.model_dump()) == set(EnrichRequest.model_fields) - {"graph_only_targets"}
    explicit = _request(["name"], False).model_dump(mode="json", exclude={"idempotency_key"})
    assert explicit["graph_only_targets"] is False
    assert request_fingerprint(dump) != request_fingerprint(explicit)


def test_the_generated_json_schema_is_a_plain_boolean() -> None:
    prop = EnrichRequest.model_json_schema()["properties"]["graph_only_targets"]
    assert prop["type"] == "boolean"
    assert "anyOf" not in prop and prop.get("nullable") is not True


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [True, False])
async def test_without_a_domain_spec_the_toggle_changes_nothing_but_is_recorded(
    toggle: bool,
) -> None:
    async def enricher(*_args: Any, **_kwargs: Any) -> EnrichResponse:
        return EnrichResponse(state="completed", fields={}, confidence=0.5, tokens_used=300)

    response = await convergence_controller.run_convergence_loop(
        request=_request(["name", "segment_score"], toggle),
        settings=Settings(l9_environment="test"),
        kb_resolver=None,
        enricher=enricher,
        domain_spec=None,
        convergence_config=ConvergenceConfig(max_passes=1),
    )
    assert _attribution(response) == {
        "graph_only_targets": toggle,
        "tokens_crm_targets": 300,
        "tokens_graph_only_targets": 0,
        "attribution": "target_set",
    }
