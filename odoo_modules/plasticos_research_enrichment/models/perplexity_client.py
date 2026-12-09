import asyncio
import json
import random

import httpx

# Non-cryptographic: retry-backoff jitter only; a dedicated instance keeps it explicit.
_RETRY_JITTER = random.Random()


class PerplexityClient:
    """Async Perplexity API client with retry and strict JSON validation."""

    BASE_URL = "https://api.perplexity.ai/chat/completions"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def query(self, prompt: str) -> dict:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": "sonar-reasoning",
            "messages": [
                {"role": "system", "content": "Return strictly valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.7,
            "max_tokens": 4000,
        }

        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=120) as client:
                    response = await client.post(
                        self.BASE_URL,
                        headers=headers,
                        json=payload,
                    )
                    response.raise_for_status()
                    content = response.json()["choices"][0]["message"]["content"]
                    parsed: dict = json.loads(content)
                    return parsed
            # Every failure the guarded calls can raise for a bad attempt (B7 / D26):
            # httpx.HTTPError covers transport, timeout and raise_for_status errors;
            # ValueError covers response.json()/json.loads (JSONDecodeError,
            # UnicodeDecodeError); KeyError, IndexError and TypeError cover a reply
            # whose shape is wrong (missing key, empty choices, null choices/content).
            # Anything else is a defect and propagates instead of being retried.
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                await asyncio.sleep((2**attempt) + _RETRY_JITTER.random())

        raise RuntimeError("Perplexity API failure after 3 attempts")
