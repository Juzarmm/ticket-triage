"""Small client for OpenAI-compatible chat completions. Only the standard library is used.

Defaults are for the Google Gemini API, which has a free tier and the same
endpoint shape as OpenAI. Override LLM_BASE_URL and LLM_MODEL for other providers.
"""

import json
import os
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class LLMError(Exception):
    """The model API failed or returned something unusable."""


class LLMNotConfigured(LLMError):
    """LLM_API_KEY is not set, so no call can be made."""


class LLMClient:
    """Call the chat completions endpoint and return the text plus the token usage."""

    def __init__(self, api_key=None, base_url=None, model=None, timeout=30):
        if api_key is None:
            api_key = os.environ.get("LLM_API_KEY", "")
        self.api_key = api_key
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.model = model or os.environ.get("LLM_MODEL") or DEFAULT_MODEL
        self.timeout = timeout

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
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:200]
            raise LLMError(f"The model API returned HTTP {error.code}. {detail}") from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise LLMError(f"Could not reach the model API: {error}") from error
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
