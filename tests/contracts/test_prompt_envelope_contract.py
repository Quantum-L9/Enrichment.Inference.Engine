"""
Prompt Response Envelope Contract
Source: app/services/prompt_builder.py — the system prompt's declared reply shape.
Markers: unit

`build_prompt` instructs the model to answer with
`{"confidence": <float>, "fields": {...}}`. That envelope is a contract between
the builder and every consumer of a completion built from it: a consumer that
treats the envelope as field values merges the two wrapper keys instead of the
requested data, and any completeness-style quality score counts both wrapper
keys as populated and reports a perfect result over an empty payload.

One consumer remains, stripping the envelope —
`validation_engine.validate_response`, on the live request path — and it is
asserted here so a refactor cannot quietly drop the behaviour (the demo
`simulation_bridge`, the other inline unwrap, was retired after N14). Every provider's reply in the active owner, Perplexity and the
P1 providers alike, passes through `validate_response`. The former consumers
`perplexity_adapter` and the `waterfall_engine` consensus path were retired in
P1 (lanes/P1_MULTI_PROVIDER.md).

This lives under tests/contracts/ because the envelope is a declared response
contract, not an implementation detail of any one adapter.

Every app import is deferred into a test body on purpose. The L9 Constitution
Gate collects this directory in a lean environment that does not install the
provider SDKs, and a module-level app import can pull
`perplexity_client` -> `import perplexity`, which fails collection there even though these tests
are deselected by that gate's marker expression. Deferring keeps the module
importable everywhere without weakening an assertion.
"""

from __future__ import annotations

ENVELOPE = {"confidence": 0.82, "fields": {"industry": "Plastics Recycling", "employee_count": 150}}


class TestUnwrapEnvelope:
    @staticmethod
    def _unwrap():
        from app.services.prompt_builder import unwrap_envelope

        return unwrap_envelope

    def test_extracts_nested_fields(self) -> None:
        assert self._unwrap()(ENVELOPE) == {
            "industry": "Plastics Recycling",
            "employee_count": 150,
        }

    def test_flat_response_passes_through(self) -> None:
        flat = {"industry": "Plastics"}
        assert self._unwrap()(flat) == flat

    def test_non_dict_fields_passes_through(self) -> None:
        """A provider that puts a string in `fields` must not lose the payload."""
        odd = {"confidence": 0.5, "fields": "not-an-object", "industry": "Plastics"}
        assert self._unwrap()(odd) == odd

    def test_empty_envelope_yields_nothing(self) -> None:
        """The dangerous case: populated wrapper, empty payload."""
        assert self._unwrap()({"confidence": 0.99, "fields": {}}) == {}


class TestLivePathsAlreadyUnwrap:
    """Regression cover for the two consumers that were already correct."""

    def test_validate_response_unwraps(self) -> None:
        from app.services.validation_engine import validate_response

        out = validate_response(ENVELOPE, None)
        assert out["industry"] == "Plastics Recycling"
        assert out["employee_count"] == 150
        assert out["confidence"] == 0.82
        assert "fields" not in out

    def test_validate_response_handles_flat(self) -> None:
        from app.services.validation_engine import validate_response

        out = validate_response({"industry": "Plastics"}, None)
        assert out["industry"] == "Plastics"
        # Missing provider confidence is 0.0 (post-#320 F1): it was a 0.5
        # default that no owner contract declared, and it let an answer with no
        # stated confidence clear a 0.5 field bar. The flat unwrap is unchanged.
        assert out["confidence"] == 0.0
