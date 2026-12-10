"""B7 / ADV-DIGEST D26: the Odoo Perplexity client's retry handler is narrowed.

``odoo_modules/plasticos_research_enrichment/models/perplexity_client.py`` retried
every ``Exception`` three times and then raised ``RuntimeError``. D26 cites it as
``perplexity_client.py:36``, the ``try:`` that owns that handler (spec:
docs/campaigns/EIE-CEG-CONV/lanes/EIE-B7-PERPLEXITY.md). The handler now catches
only what the guarded calls raise for a bad attempt:

* every failure an attempt can produce is still retried, and after three attempts
  the same ``RuntimeError`` is raised;
* a programming error now propagates on the first attempt instead of being
  retried and replaced by ``RuntimeError``.

The module is loaded from its file, so the addon package's ``__init__`` (which
imports the rest of the Odoo addon) is not executed.
"""

from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

pytestmark = pytest.mark.unit

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "odoo_modules/plasticos_research_enrichment/models/perplexity_client.py"
)
GOOD_CONTENT = {"answer": 42}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("b7_odoo_perplexity_client", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _response(status: int = 200, body: Any = None, raw: bytes | None = None) -> httpx.Response:
    request = httpx.Request("POST", "https://api.perplexity.ai/chat/completions")
    if raw is not None:
        return httpx.Response(status, content=raw, request=request)
    return httpx.Response(status, json=body, request=request)


def _reply(content: Any) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}}]}


class _FakeClient:
    """Stands in for ``httpx.AsyncClient``; each ``post`` takes the next outcome."""

    def __init__(self, outcomes: list[Any], posts: list[int]) -> None:
        self._outcomes = outcomes
        self._posts = posts

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        self._posts.append(1)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        assert isinstance(outcome, httpx.Response)
        return outcome


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    """Run ``PerplexityClient.query`` against scripted outcomes; sleeps are recorded, not taken."""
    module = _load()
    posts: list[int] = []
    sleeps: list[float] = []

    async def _no_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(module.asyncio, "sleep", _no_sleep)

    async def run(outcomes: list[Any]) -> Any:
        monkeypatch.setattr(
            module.httpx, "AsyncClient", lambda **kwargs: _FakeClient(outcomes, posts)
        )
        return await module.PerplexityClient("test-key").query("prompt")

    run.posts = posts  # type: ignore[attr-defined]
    run.sleeps = sleeps  # type: ignore[attr-defined]
    return run


# ── expected failures: still retried, then the same RuntimeError ─────────────

EXPECTED_FAILURES = {
    "connect error": lambda: httpx.ConnectError("refused"),
    "read timeout": lambda: httpx.ReadTimeout("slow"),
    "http 500 (raise_for_status)": lambda: _response(500, {"error": "boom"}),
    "http 429 (raise_for_status)": lambda: _response(429, {"error": "slow down"}),
    "body is not json": lambda: _response(raw=b"<html>gateway</html>"),
    "body is not utf-8": lambda: _response(raw=b"\xff\xfe\xfa"),
    "no choices key": lambda: _response(body={"id": "x"}),
    "empty choices": lambda: _response(body={"choices": []}),
    "null choices": lambda: _response(body={"choices": None}),
    "null content": lambda: _response(body=_reply(None)),
    "content is not json": lambda: _response(body=_reply("not json")),
}


@pytest.mark.parametrize("make", EXPECTED_FAILURES.values(), ids=EXPECTED_FAILURES.keys())
async def test_an_expected_failure_is_retried_then_raises_as_before(client: Any, make: Any) -> None:
    with pytest.raises(RuntimeError, match="Perplexity API failure after 3 attempts"):
        await client([make(), make(), make()])
    assert len(client.posts) == 3
    assert len(client.sleeps) == 3


async def test_a_retried_failure_then_success_returns_the_parsed_reply(client: Any) -> None:
    result = await client(
        [httpx.ReadTimeout("slow"), _response(body=_reply(json.dumps(GOOD_CONTENT)))]
    )
    assert result == GOOD_CONTENT
    assert len(client.posts) == 2
    assert len(client.sleeps) == 1


async def test_a_good_first_reply_is_returned_without_retry(client: Any) -> None:
    assert await client([_response(body=_reply(json.dumps(GOOD_CONTENT)))]) == GOOD_CONTENT
    assert (len(client.posts), len(client.sleeps)) == (1, 0)


# ── programming errors: propagate on the first attempt ──────────────────────


class _DefectError(RuntimeError):
    pass


PROGRAMMING_ERRORS = {
    "AttributeError": lambda: AttributeError("'NoneType' object has no attribute 'post'"),
    "NameError": lambda: NameError("name 'clinet' is not defined"),
    "RuntimeError subclass": lambda: _DefectError("defect"),
    "httpx.InvalidURL": lambda: httpx.InvalidURL("bad base url"),
}


@pytest.mark.parametrize("make", PROGRAMMING_ERRORS.values(), ids=PROGRAMMING_ERRORS.keys())
async def test_a_programming_error_propagates_instead_of_being_retried(
    client: Any, make: Any
) -> None:
    error = make()
    with pytest.raises(type(error)) as raised:
        await client([error, error, error])
    assert raised.value is error  # the original error, not "failure after 3 attempts"
    assert (len(client.posts), len(client.sleeps)) == (1, 0)


# ── planted self-check: the handler is narrow in the source ─────────────────


def _handler_types(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                names.append("<bare>")
            elif isinstance(node.type, ast.Tuple):
                names.extend(ast.unparse(elt) for elt in node.type.elts)
            else:
                names.append(ast.unparse(node.type))
    return names


def test_no_broad_handler_remains_in_the_client() -> None:
    names = _handler_types(ast.parse(MODULE_PATH.read_text(encoding="utf-8")))
    assert names == ["httpx.HTTPError", "ValueError", "KeyError", "IndexError", "TypeError"]


def test_the_broad_handler_check_fires_on_a_planted_source() -> None:
    planted = "try:\n    pass\nexcept Exception:\n    pass\ntry:\n    pass\nexcept:\n    pass\n"
    assert _handler_types(ast.parse(planted)) == ["Exception", "<bare>"]
