import io
import json
import urllib.error

import pytest

from app.llm import LLMClient, LLMError, LLMNotConfigured

OK = {
    "choices": [{"message": {"content": '{"category": "bug"}'}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
}
MESSAGES = [{"role": "user", "content": "The app crashes."}]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def make_response(payload):
    return FakeResponse(json.dumps(payload).encode("utf-8"))


def http_error(code, body, headers=None):
    return urllib.error.HTTPError("https://example.test", code, "error", headers or {}, io.BytesIO(body.encode("utf-8")))


def make_client(**kwargs):
    waits = []
    client = LLMClient(
        api_key="test-key",
        base_url="https://example.test/v1",
        model="test-model",
        sleep=waits.append,
        **kwargs,
    )
    return client, waits


def answer_with(answers):
    """A fake urlopen: return the next answer, or raise it when it is an error."""

    def fake_urlopen(request, timeout=None):
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return fake_urlopen


def test_chat_posts_to_the_chat_completions_endpoint(monkeypatch):
    seen = []

    def fake_urlopen(request, timeout=None):
        seen.append(request)
        return make_response(OK)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client, waits = make_client()
    content, usage = client.chat(MESSAGES)
    assert content == '{"category": "bug"}'
    assert usage == {"prompt_tokens": 10, "completion_tokens": 5}
    assert len(seen) == 1
    assert seen[0].full_url == "https://example.test/v1/chat/completions"
    assert json.loads(seen[0].data)["model"] == "test-model"
    assert waits == []


def test_chat_without_a_key_raises_before_any_call(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no HTTP call expected")

    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(LLMNotConfigured):
        LLMClient(api_key="").chat(MESSAGES)


def test_chat_waits_the_time_the_api_asks_for_and_retries(monkeypatch):
    answers = [http_error(429, '{"error": {"message": "Quota exceeded. Please retry in 7.5s."}}'), make_response(OK)]
    monkeypatch.setattr("urllib.request.urlopen", answer_with(answers))
    client, waits = make_client()
    content, _ = client.chat(MESSAGES)
    assert content == '{"category": "bug"}'
    assert waits == [7.5]


def test_chat_uses_a_growing_backoff_on_a_503(monkeypatch):
    busy = '{"error": {"message": "This model is currently experiencing high demand."}}'
    answers = [http_error(503, busy), http_error(503, busy), make_response(OK)]
    monkeypatch.setattr("urllib.request.urlopen", answer_with(answers))
    client, waits = make_client()
    content, _ = client.chat(MESSAGES)
    assert content == '{"category": "bug"}'
    assert waits == [2, 4]


def test_chat_honors_the_retry_after_header(monkeypatch):
    answers = [http_error(429, "slow down", headers={"Retry-After": "3"}), make_response(OK)]
    monkeypatch.setattr("urllib.request.urlopen", answer_with(answers))
    client, waits = make_client()
    client.chat(MESSAGES)
    assert waits == [3.0]


def test_chat_gives_up_after_the_last_attempt(monkeypatch):
    counts = {"n": 0}

    def always_busy(request, timeout=None):
        counts["n"] += 1
        raise http_error(503, '{"error": {"message": "high demand"}}')

    monkeypatch.setattr("urllib.request.urlopen", always_busy)
    client, waits = make_client(max_attempts=3)
    with pytest.raises(LLMError, match="HTTP 503"):
        client.chat(MESSAGES)
    assert counts["n"] == 3
    assert waits == [2, 4]


def test_chat_does_not_retry_a_400(monkeypatch):
    counts = {"n": 0}

    def bad_request(request, timeout=None):
        counts["n"] += 1
        raise http_error(400, '{"error": {"message": "API key not valid"}}')

    monkeypatch.setattr("urllib.request.urlopen", bad_request)
    client, waits = make_client()
    with pytest.raises(LLMError, match="HTTP 400"):
        client.chat(MESSAGES)
    assert counts["n"] == 1
    assert waits == []


def test_chat_reports_a_bad_shape(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout=None: make_response({"unexpected": True}))
    client, _ = make_client()
    with pytest.raises(LLMError, match="unexpected shape"):
        client.chat(MESSAGES)


def test_chat_reports_a_network_error(monkeypatch):
    def offline(request, timeout=None):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    client, waits = make_client()
    with pytest.raises(LLMError, match="Could not reach the model API"):
        client.chat(MESSAGES)
    assert waits == []
