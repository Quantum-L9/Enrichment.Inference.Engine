"""Operator spend clamp for Perplexity requests (D11).

Two optional settings pin every outbound Perplexity request to one model and one
search context size, whatever the optimizer, the settings fallback or a caller
chose. Both default to None, which changes nothing.

This module is deliberately free of engine imports so `app.core.config` can
validate against it and `app.services.perplexity_client` (the one transport
every Perplexity request goes through) can apply it. `SONAR_MODEL_IDS` and
`SONAR_CONTEXT_SIZES` mirror `app.engines.search_optimizer.SonarModel` and
`SearchContextSize`; a test pins the two together.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

SONAR_MODEL_IDS: frozenset[str] = frozenset(
    {"sonar", "sonar-pro", "sonar-reasoning", "sonar-reasoning-pro", "sonar-deep-research"}
)
SONAR_CONTEXT_SIZES: frozenset[str] = frozenset({"low", "medium", "high"})


@dataclass(frozen=True)
class SonarClamp:
    """The operator's pinned model and context size; None leaves that choice alone."""

    model: str | None = None
    context: str | None = None

    @property
    def active(self) -> bool:
        return self.model is not None or self.context is not None


def validate_clamp_value(name: str, value: str | None, allowed: frozenset[str]) -> str | None:
    """Return `value` when it is None or allowed; refuse anything else by name."""
    if value is None:
        return None
    if value not in allowed:
        msg = f"{name}={value!r} is not one of {sorted(allowed)}"
        raise ValueError(msg)
    return value


def clamp_from(settings: Any) -> SonarClamp:
    """The clamp a settings object carries.

    Anything that is not a valid clamp string reads as unset. That keeps a
    stand-in settings object (a mock, a namespace without the fields) from
    pinning requests by accident; real `Settings` refuses invalid values at load.
    """
    model = getattr(settings, "l9_sonar_model_clamp", None)
    context = getattr(settings, "l9_sonar_context_clamp", None)
    return SonarClamp(
        model=model if isinstance(model, str) and model in SONAR_MODEL_IDS else None,
        context=context if isinstance(context, str) and context in SONAR_CONTEXT_SIZES else None,
    )


def effective_model(model: str, clamp: SonarClamp) -> str:
    """The model a request will use under `clamp`."""
    return clamp.model or model


def clamp_payload(payload: Mapping[str, Any], clamp: SonarClamp) -> dict[str, Any]:
    """A copy of `payload` pinned to the clamp; the input is never mutated.

    With the clamp unset the copy is equal to the input, so a request is
    byte-identical to what it was before the clamp existed. A model clamp
    drops `reasoning_effort`: it applies to reasoning models only, and the
    clamp exists to keep a request cheap. A context clamp sets
    `web_search_options.search_context_size`, adding the block when the
    payload had none (the settings-fallback path builds none).
    """
    pinned = dict(payload)
    if clamp.model is not None:
        pinned["model"] = clamp.model
        pinned.pop("reasoning_effort", None)
    if clamp.context is not None:
        options = dict(pinned.get("web_search_options") or {})
        options["search_context_size"] = clamp.context
        pinned["web_search_options"] = options
    return pinned
