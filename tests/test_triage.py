import json

import pytest

from app.budget import Budget, BudgetExceeded
from app.triage import (
    CATEGORIES,
    PRIORITIES,
    SYSTEM_PROMPT,
    InvalidResponse,
    TriageService,
    build_messages,
    parse_response,
)
from tests.fakes import FakeLLM, reply


def test_prompt_lists_every_category_and_priority():
    for category in CATEGORIES:
        assert category in SYSTEM_PROMPT
    for priority in PRIORITIES:
        assert priority in SYSTEM_PROMPT
    assert "JSON" in SYSTEM_PROMPT


def test_build_messages_puts_the_ticket_second():
    messages = build_messages("The app crashes.")
    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[1]["content"] == "The app crashes."


def test_parse_response_reads_json():
    result = parse_response(reply(category="billing", priority="normal"))
    assert result.category == "billing"
    assert result.priority == "normal"
    assert result.summary == "The app crashes on the Reports page."
    assert result.draft_reply.startswith("Thanks for the report.")


def test_parse_response_reads_json_inside_a_code_fence():
    text = "```json\n" + reply(category="how_to", priority="low") + "\n```"
    assert parse_response(text).category == "how_to"


def test_parse_response_ignores_text_around_the_object():
    text = "Here is the answer:\n" + reply(category="other", priority="normal") + "\nDone."
    assert parse_response(text).category == "other"


def test_parse_response_strips_spaces():
    text = json.dumps(
        {"category": "bug", "priority": "high", "summary": "  Short.  ", "draft_reply": "  Hello.  "}
    )
    result = parse_response(text)
    assert result.summary == "Short."
    assert result.draft_reply == "Hello."


@pytest.mark.parametrize("content", ["", "not json", "[1, 2, 3]", "{broken json}"])
def test_parse_response_rejects_non_objects(content):
    with pytest.raises(InvalidResponse):
        parse_response(content)


def test_parse_response_rejects_unknown_category():
    with pytest.raises(InvalidResponse, match="unknown category"):
        parse_response(reply(category="shipping"))


def test_parse_response_rejects_unknown_priority():
    with pytest.raises(InvalidResponse, match="unknown priority"):
        parse_response(reply(priority="critical"))


def test_parse_response_rejects_missing_fields():
    with pytest.raises(InvalidResponse, match="summary"):
        parse_response(json.dumps({"category": "bug", "priority": "high", "draft_reply": "Hello."}))
    with pytest.raises(InvalidResponse, match="draft reply"):
        parse_response(json.dumps({"category": "bug", "priority": "high", "summary": "Short."}))
    with pytest.raises(InvalidResponse, match="summary"):
        parse_response(json.dumps({"category": "bug", "priority": "high", "summary": "  ", "draft_reply": "Hi."}))


def test_service_calls_the_model_and_records_the_cost(tmp_path):
    fake = FakeLLM(reply(category="account", priority="urgent"))
    budget = Budget(fake.model, db_path=tmp_path / "t.db", daily_budget_usd=1.0)
    result, usage = TriageService(fake, budget).triage("Someone logged into my account.")
    assert result.category == "account"
    assert result.priority == "urgent"
    assert usage["prompt_tokens"] == 120
    assert usage["completion_tokens"] == 60
    assert usage["cost_usd"] == budget.cost(120, 60)
    assert budget.spend_today()["requests"] == 1


def test_service_stops_before_the_call_when_the_budget_is_gone(tmp_path):
    fake = FakeLLM(reply())
    budget = Budget(fake.model, db_path=tmp_path / "t.db", daily_budget_usd=0.0)
    with pytest.raises(BudgetExceeded):
        TriageService(fake, budget).triage("The app crashes.")
    assert fake.calls == []
    assert budget.spend_today()["requests"] == 0


def test_service_records_the_cost_even_when_the_answer_is_unusable(tmp_path):
    fake = FakeLLM("no json here")
    budget = Budget(fake.model, db_path=tmp_path / "t.db", daily_budget_usd=1.0)
    with pytest.raises(InvalidResponse):
        TriageService(fake, budget).triage("The app crashes.")
    assert budget.spend_today()["requests"] == 1
