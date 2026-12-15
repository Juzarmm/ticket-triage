"""Small client for OpenAI-compatible chat completions. Only the standard library is used.

Defaults are for the Google Gemini API, which has a free tier and the same
endpoint shape as OpenAI. Override LLM_BASE_URL and LLM_MODEL for other providers.
"""

import json
import os
import re
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-3.5-flash-lite"

# Free tiers answer 429 (rate limit) or 503 (high demand) from time to time.
# These answers cost nothing, so wait a little and try again.
RETRY_STATUS = (429, 500, 502, 503, 504)
MAX_ATTEMPTS = 5
BACKOFF_SECONDS = (2, 4, 8, 16)
MAX_WAIT_SECONDS = 65


class LLMError(Exception):
    """The model API failed or returned something unusable."""


class LLMNotConfigured(LLMError):
    """LLM_API_KEY is not set, so no call can be made."""


class LLMClient:
    """Call the chat completions endpoint and return the text plus the token usage."""

    def __init__(self, api_key=None, base_url=None, model=None, timeout=30, max_attempts=MAX_ATTEMPTS, sleep=time.sleep):
        if api_key is None:
            api_key = os.environ.get("LLM_API_KEY", "")
        self.api_key = api_key
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.model = model or os.environ.get("LLM_MODEL") or DEFAULT_MODEL
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.sleep = sleep

    @staticmethod
    def _wait_seconds(error, body, attempt):
        """How long to wait after a temporary error: the API hint, or a growing backoff."""
        hint = None
        header = error.headers.get("Retry-After") if error.headers else None
        if header:
            try:
                hint = float(header)
            except ValueError:
                hint = None
        if hint is None:
            match = re.search(r"retry in (\d+(?:\.\d+)?)\s*s", body, re.IGNORECASE)
            if match:
                hint = float(match.group(1))
        if hint is None:
            hint = BACKOFF_SECONDS[min(attempt - 1, len(BACKOFF_SECONDS) - 1)]
        return max(0.0, min(hint, MAX_WAIT_SECONDS))

    def _request(self, request):
        """Do the HTTP call. Wait and retry on a temporary error (429 or 5xx)."""
        for attempt in range(1, self.max_attempts + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                body = error.read().decode("utf-8", "replace")
                if error.code in RETRY_STATUS and attempt < self.max_attempts:
                    self.sleep(self._wait_seconds(error, body, attempt))
                    continue
                raise LLMError(f"The model API returned HTTP {error.code}. {body[:200]}") from error
            except (urllib.error.URLError, OSError, ValueError) as error:
                raise LLMError(f"Could not reach the model API: {error}") from error

    def chat(self, messages, max_tokens=300):
        """Send one chat request. Return (content, {"prompt_tokens", "completion_tokens"})."""
        if not self.api_key:
            raise LLMNotConfigured("The model is not configured. Set LLM_API_KEY.")
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        data = self._request(request)
        try:
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            used = {
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
            }
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise LLMError("The model API returned an unexpected shape.") from error
        return content, used
