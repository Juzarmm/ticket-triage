import json

import pytest

from app.budget import Budget
from app.evaluate import EvalTicket, evaluate, format_report, load_tickets, score
from tests.fakes import FakeLLM, reply


def write_file(tmp_path, lines):
    path = tmp_path / "tickets.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_load_tickets_reads_jsonl_and_skips_blank_lines(tmp_path):
    path = write_file(
        tmp_path,
        [
            '{"text": "The app crashes.", "category": "bug", "priority": "high"}',
            "",
            '{"text": "It would be nice to have dark mode.", "category": "feature_request", "priority": "low"}',
        ],
    )
    tickets = load_tickets(path)
    assert tickets == [
        EvalTicket("The app crashes.", "bug", "high"),
        EvalTicket("It would be nice to have dark mode.", "feature_request", "low"),
    ]


def test_load_tickets_reports_bad_lines(tmp_path):
    path = write_file(tmp_path, ["{not json}"])
    with pytest.raises(ValueError, match="bad ticket line"):
        load_tickets(path)


def test_score_counts_category_priority_and_both():
    tickets = [
        EvalTicket("a", "bug", "high"),
        EvalTicket("b", "bug", "high"),
        EvalTicket("c", "bug", "high"),
        EvalTicket("d", "bug", "high"),
    ]
    predictions = [("bug", "high"), ("bug", "low"), ("billing", "high"), None]
    result = score(tickets, predictions)
    assert result["count"] == 4
    assert result["valid"] == pytest.approx(0.75)
    assert result["category"] == pytest.approx(0.50)
    assert result["priority"] == pytest.approx(0.50)
    assert result["both"] == pytest.approx(0.25)


def test_evaluate_scores_keyword_rules_and_the_model(tmp_path):
    tickets = [
        EvalTicket("The app crashes every time I open Reports.", "bug", "high"),
        EvalTicket("It would be nice to have a dark mode.", "feature_request", "low"),
    ]
    fake = FakeLLM(reply(category="bug", priority="high"), reply(category="other", priority="low"))
    budget = Budget(fake.model, db_path=tmp_path / "t.db", daily_budget_usd=1.0)
    report = evaluate(tickets, llm=fake, budget=budget)
    assert report["keyword"]["count"] == 2
    assert report["llm"]["category"] == pytest.approx(0.5)
    assert report["llm"]["priority"] == pytest.approx(1.0)
    assert report["llm"]["both"] == pytest.approx(0.5)
    assert report["llm"]["valid"] == pytest.approx(1.0)
    assert report["llm"]["errors"] == []
    assert report["llm"]["cost_usd"] == pytest.approx(2 * budget.cost(120, 60), abs=1e-6)
    assert budget.spend_today()["requests"] == 2


def test_evaluate_counts_a_failed_model_call_and_its_cost(tmp_path):
    tickets = [EvalTicket("The app crashes.", "bug", "high")]
    fake = FakeLLM("sorry, no json")
    budget = Budget(fake.model, db_path=tmp_path / "t.db", daily_budget_usd=1.0)
    report = evaluate(tickets, llm=fake, budget=budget)
    assert report["llm"]["valid"] == 0.0
    assert report["llm"]["both"] == 0.0
    assert len(report["llm"]["errors"]) == 1
    assert report["llm"]["cost_usd"] == pytest.approx(budget.cost(120, 60), abs=1e-6)


def test_evaluate_without_a_model_scores_only_keywords():
    tickets = [EvalTicket("It would be nice to have a dark mode.", "feature_request", "low")]
    report = evaluate(tickets)
    assert list(report) == ["keyword"]
    assert report["keyword"]["both"] == pytest.approx(1.0)


def test_format_report_shows_both_methods_and_the_cost():
    tickets = [EvalTicket("It would be nice to have a dark mode.", "feature_request", "low")]
    report = evaluate(tickets)
    report["llm"] = {"count": 1, "valid": 1.0, "category": 1.0, "priority": 1.0, "both": 1.0, "cost_usd": 0.0013, "errors": []}
    text = format_report(report, "gemini-3.5-flash-lite")
    assert "1 tickets, model gemini-3.5-flash-lite" in text
    assert "keyword" in text and "llm" in text
    assert "100.0%" in text
    assert "$0.0013" in text


def test_eval_file_has_valid_tickets():
    tickets = load_tickets("evals/tickets.jsonl")
    assert len(tickets) >= 20
    allowed_categories = {"billing", "account", "bug", "how_to", "feature_request", "other"}
    allowed_priorities = {"low", "normal", "high", "urgent"}
    for ticket in tickets:
        assert ticket.category in allowed_categories
        assert ticket.priority in allowed_priorities
        assert ticket.text.strip()
    assert {ticket.category for ticket in tickets} == allowed_categories
    assert {ticket.priority for ticket in tickets} == allowed_priorities
