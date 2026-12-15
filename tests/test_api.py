from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.budget import utc_day
from app.llm import LLMClient, LLMError
from app.main import create_app
from tests.fakes import FakeLLM, reply

COST_ONE_CALL = round(120 * 0.30 / 1_000_000 + 60 * 2.50 / 1_000_000, 8)


def make_client(tmp_path, llm, **kwargs):
    app = create_app(llm=llm, db_path=tmp_path / "test.db", **kwargs)
    return TestClient(app)


def test_home_page_has_the_form_and_the_script(tmp_path):
    response = make_client(tmp_path, FakeLLM(reply())).get("/")
    assert response.status_code == 200
    assert "Ticket Triage AI" in response.text
    assert 'fetch("/triage"' in response.text


def test_health(tmp_path):
    assert make_client(tmp_path, FakeLLM(reply())).get("/health").json() == {"status": "ok"}


def test_triage_returns_fields_and_usage(tmp_path):
    fake = FakeLLM(reply())
    response = make_client(tmp_path, fake, daily_budget_usd=0.50).post(
        "/triage", json={"text": "The app crashes every time I open the Reports page."}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["category"] == "bug"
    assert body["priority"] == "high"
    assert body["summary"] == "The app crashes on the Reports page."
    assert body["draft_reply"].startswith("Thanks for the report.")
    assert body["usage"]["model"] == "gemini-3.5-flash-lite"
    assert body["usage"]["prompt_tokens"] == 120
    assert body["usage"]["completion_tokens"] == 60
    assert body["usage"]["cost_usd"] == pytest.approx(COST_ONE_CALL)
    assert body["usage"]["spent_today_usd"] == pytest.approx(COST_ONE_CALL)
    assert body["usage"]["daily_budget_usd"] == pytest.approx(0.50)
    assert body["usage"]["remaining_today_usd"] == pytest.approx(0.50 - COST_ONE_CALL)


def test_triage_sends_the_ticket_and_the_system_prompt(tmp_path):
    fake = FakeLLM(reply())
    text = "How do I share a report with a teammate?"
    make_client(tmp_path, fake).post("/triage", json={"text": text})
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["max_tokens"] == 300
    assert call["messages"][0]["role"] == "system"
    assert "feature_request" in call["messages"][0]["content"]
    assert call["messages"][1] == {"role": "user", "content": text}


def test_triage_rejects_bad_input(tmp_path):
    client = make_client(tmp_path, FakeLLM(reply()))
    assert client.post("/triage", json={"text": ""}).status_code == 422
    assert client.post("/triage", json={"text": "   "}).status_code == 422
    assert client.post("/triage", json={"text": "x" * 2001}).status_code == 422
    assert client.post("/triage", json={}).status_code == 422
    assert client.post("/triage", json={"text": "hello", "extra": 1}).status_code == 422


def test_usage_starts_at_zero(tmp_path):
    body = make_client(tmp_path, FakeLLM(reply()), daily_budget_usd=0.50).get("/usage").json()
    assert body["day"] == utc_day()
    assert body["model"] == "gemini-3.5-flash-lite"
    assert body["requests"] == 0
    assert body["spent_usd"] == 0
    assert body["budget_usd"] == pytest.approx(0.50)
    assert body["remaining_usd"] == pytest.approx(0.50)


def test_usage_counts_the_calls(tmp_path):
    client = make_client(tmp_path, FakeLLM(reply()), daily_budget_usd=0.50)
    client.post("/triage", json={"text": "The app crashes."})
    client.post("/triage", json={"text": "The app crashes again."})
    body = client.get("/usage").json()
    assert body["requests"] == 2
    assert body["prompt_tokens"] == 240
    assert body["completion_tokens"] == 120
    assert body["spent_usd"] == pytest.approx(2 * COST_ONE_CALL, abs=1e-6)
    assert body["remaining_usd"] == pytest.approx(0.50 - 2 * COST_ONE_CALL, abs=1e-6)


def test_triage_returns_429_when_the_daily_budget_is_used_up(tmp_path):
    fake = FakeLLM(reply())
    client = make_client(tmp_path, fake, daily_budget_usd=0.0)
    response = client.post("/triage", json={"text": "The app crashes."})
    assert response.status_code == 429
    assert "Daily budget reached" in response.json()["detail"]
    assert fake.calls == []


def test_budget_stops_the_second_call_when_money_runs_out(tmp_path):
    fake = FakeLLM(reply())
    # Enough for one worst-case call, but not for two.
    client = make_client(tmp_path, fake, daily_budget_usd=0.001)
    assert client.post("/triage", json={"text": "First ticket."}).status_code == 200
    second = client.post("/triage", json={"text": "Second ticket."})
    assert second.status_code == 429
    assert len(fake.calls) == 1


def test_triage_returns_502_when_the_model_returns_bad_json(tmp_path):
    client = make_client(tmp_path, FakeLLM("I cannot help with that."))
    response = client.post("/triage", json={"text": "The app crashes."})
    assert response.status_code == 502
    assert "JSON" in response.json()["detail"]
    # The call still used tokens, so the cost is recorded.
    assert client.get("/usage").json()["requests"] == 1


def test_triage_returns_502_when_the_model_api_fails(tmp_path):
    fake = FakeLLM(reply(), error=LLMError("The model API returned HTTP 500."))
    response = make_client(tmp_path, fake).post("/triage", json={"text": "The app crashes."})
    assert response.status_code == 502
    assert "HTTP 500" in response.json()["detail"]


def test_triage_returns_503_without_an_api_key(tmp_path):
    client = make_client(tmp_path, LLMClient(api_key=""))
    response = client.post("/triage", json={"text": "The app crashes."})
    assert response.status_code == 503
    assert "LLM_API_KEY" in response.json()["detail"]


def test_usage_counts_requests_from_previous_days_as_today_only(tmp_path):
    """Spend rows carry a day, so the limit resets each UTC day."""
    import sqlite3

    client = make_client(tmp_path, FakeLLM(reply()), daily_budget_usd=0.50)
    client.post("/triage", json={"text": "The app crashes."})
    db_path = tmp_path / "test.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE spend SET day = '2000-01-01'")
    body = client.get("/usage").json()
    assert body["requests"] == 0
    assert body["spent_usd"] == 0
    assert datetime.now(timezone.utc).date().isoformat() >= "2026-01-01"
