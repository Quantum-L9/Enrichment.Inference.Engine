"""perplexity_client reads the JSON out of a response_format "text" reply."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.perplexity_client import _json_text, _parse_completion


def _completion(content: object) -> SimpleNamespace:
    return SimpleNamespace(
        usage=SimpleNamespace(total_tokens=4),
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        model="sonar",
    )


def test_plain_json_reply_parses() -> None:
    assert _parse_completion(_completion('{"a": 1}'), {}, 0.0).data == {"a": 1}


def test_fenced_json_reply_parses() -> None:
    reply = '```json\n{"a": 1}\n```'
    assert _parse_completion(_completion(reply), {}, 0.0).data == {"a": 1}


def test_think_section_then_fenced_json_parses() -> None:
    reply = '<think>reasoning about the entity</think>\n```json\n{"a": 1}\n```'
    assert _parse_completion(_completion(reply), {}, 0.0).data == {"a": 1}


def test_prose_reply_stays_the_raw_fallback() -> None:
    assert _parse_completion(_completion("no json here"), {}, 0.0).data == {"_raw": "no json here"}


def test_unclosed_think_and_non_string_are_left_alone() -> None:
    assert _json_text("<think>still thinking") == "<think>still thinking"
    assert _json_text(None) is None


def test_longer_and_tilde_fences_parse() -> None:
    assert _parse_completion(_completion('````json\n{"a": 1}\n````'), {}, 0.0).data == {"a": 1}
    assert _parse_completion(_completion('```json\n{"a": 1}\n`````'), {}, 0.0).data == {"a": 1}
    assert _parse_completion(_completion('~~~\n{"a": 1}\n~~~'), {}, 0.0).data == {"a": 1}


def test_mismatched_or_short_closing_fence_stays_raw() -> None:
    reply = '````json\n{"a": 1}\n```'
    assert _parse_completion(_completion(reply), {}, 0.0).data == {"_raw": reply}
