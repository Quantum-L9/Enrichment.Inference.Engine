"""`hash_api_key` is a pure extraction of the inbound key hashing (lane SCAN-AUTH).

`app/core/auth.py` is a chassis module (INV-ARCH-03): authentication must not
change. These tests pin the helper to the hashing `verify_api_key` did inline
before the extraction, and pin `verify_api_key`'s outcomes to it.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from collections.abc import Iterator
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.core.auth import hash_api_key, verify_api_key
from app.core.config import get_settings

# FIPS 180-2 SHA-256 test vector for the message "abc".
_SHA256_OF_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def _pre_extraction(value: str) -> str:
    """The exact expression `verify_api_key` used before `hash_api_key` existed."""
    return hashlib.sha256(value.encode()).hexdigest()


def test_known_answer_is_lowercase_hex_sha256_of_utf8() -> None:
    assert hash_api_key("abc") == _SHA256_OF_ABC


@pytest.mark.parametrize(
    "value",
    [
        "",
        "abc",
        "ключ-ünïcödé-🔑",
        " leading and trailing whitespace ",
        secrets.token_urlsafe(32),
        secrets.token_hex(64),
    ],
    # Fixed ids: the generated values differ per process, and pytest-xdist
    # refuses a run whose workers collect different test ids.
    ids=["empty", "ascii", "unicode", "whitespace", "urlsafe-random", "hex-random"],
)
def test_matches_the_pre_extraction_hashing(value: str) -> None:
    assert hash_api_key(value) == _pre_extraction(value)


@pytest.fixture
def configured_value() -> Iterator[str]:
    """A generated credential whose stored hash is configured through the helper."""
    value = secrets.token_urlsafe(32)
    with patch.dict(os.environ, {"API_KEY_HASH": hash_api_key(value)}):
        get_settings.cache_clear()
        try:
            yield value
        finally:
            get_settings.cache_clear()


def test_verify_accepts_the_configured_value(configured_value: str) -> None:
    assert verify_api_key(configured_value) == configured_value


def test_verify_refuses_another_value_with_403(configured_value: str) -> None:
    with pytest.raises(HTTPException, check=lambda e: e.status_code == 403):
        verify_api_key(configured_value + "x")


@pytest.mark.parametrize("missing", [None, ""])
def test_verify_refuses_a_missing_value_with_401(
    configured_value: str, missing: str | None
) -> None:
    with pytest.raises(HTTPException, check=lambda e: e.status_code == 401):
        verify_api_key(missing)
