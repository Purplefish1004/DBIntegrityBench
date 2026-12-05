"""OpenAI-compatible chat client. The API key stays in the Authorization header."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

RETRYABLE = {429, 500, 502, 503, 504}


class APIError(RuntimeError):
    pass


def chat_completion(
    *,
    messages: list[dict],
    tools: list[dict],
    model: str,
    base_url: str,
    api_key: str,
    opener=None,
    timeout: int = 90,
    temperature: float = 0,
    max_tokens: int = 512,
) -> dict:
    if not base_url:
        raise APIError("OPENAI_BASE_URL is empty")
    if not api_key:
        raise APIError("OPENAI_API_KEY is empty")
    url = base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": messages,
        "tools": tools,
    }
    encoded = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=encoded,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    open_url = opener or urllib.request.urlopen
    last_error = "request failed"
    for _attempt in range(3):
        try:
            with open_url(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error.read().decode("utf-8", errors="replace")
            if error.code not in RETRYABLE:
                raise APIError(f"HTTP {error.code}: {last_error}") from error
        except urllib.error.URLError as error:
            raise APIError(str(error.reason)) from error
    raise APIError(last_error)


def credentials_from_env() -> tuple[str, str, str]:
    return (
        os.environ.get("DBINTEGRITY_MODEL", ""),
        os.environ.get("OPENAI_BASE_URL", ""),
        os.environ.get("OPENAI_API_KEY", ""),
    )
