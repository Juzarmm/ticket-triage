import pytest

from app.budget import PRICES_PER_MILLION, Budget, BudgetExceeded, utc_day


def make_budget(tmp_path, **kwargs):
    return Budget("gemini-3.5-flash-lite", db_path=tmp_path / "t.db", **kwargs)


def test_cost_matches_the_price_table(tmp_path):
    budget = make_budget(tmp_path)
    input_price, output_price = PRICES_PER_MILLION["gemini-3.5-flash-lite"]
    assert budget.input_price == input_price
    assert budget.output_price == output_price
    assert budget.cost(1_000_000, 0) == pytest.approx(0.30)
    assert budget.cost(0, 1_000_000) == pytest.approx(2.50)
    assert budget.cost(120, 60) == pytest.approx(120 * 0.30 / 1e6 + 60 * 2.50 / 1e6)


def test_estimate_uses_max_output_tokens(tmp_path):
    budget = make_budget(tmp_path)
    messages = [{"role": "system", "content": "x" * 400}, {"role": "user", "content": "y" * 80}]
    prompt_tokens, max_tokens, cost = budget.estimate(messages, 300)
    assert prompt_tokens == (400 // 4 + 8) + (80 // 4 + 8)
    assert max_tokens == 300
    assert cost == budget.cost(prompt_tokens, 300)
    assert cost == pytest.approx(budget.cost(prompt_tokens, 300))


def test_unknown_model_needs_a_price_override(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_PRICE_INPUT_PER_M", raising=False)
    monkeypatch.delenv("LLM_PRICE_OUTPUT_PER_M", raising=False)
    with pytest.raises(ValueError, match="LLM_PRICE_INPUT_PER_M"):
        Budget("my-local-model", db_path=tmp_path / "t.db")
    monkeypatch.setenv("LLM_PRICE_INPUT_PER_M", "1.0")
    monkeypatch.setenv("LLM_PRICE_OUTPUT_PER_M", "2.0")
    budget = Budget("my-local-model", db_path=tmp_path / "t.db")
    assert budget.cost(1_000_000, 500_000) == pytest.approx(2.0)


def test_budget_amount_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("DAILY_BUDGET_USD", "1.25")
    assert make_budget(tmp_path).daily_budget_usd == 1.25
    monkeypatch.setenv("DAILY_BUDGET_USD", "-1")
    with pytest.raises(ValueError, match="zero or more"):
        make_budget(tmp_path)


def test_check_allows_a_call_that_fits(tmp_path):
    budget = make_budget(tmp_path, daily_budget_usd=0.01)
    budget.check(0.001)  # must not raise


def test_check_raises_when_the_call_would_pass_the_limit(tmp_path):
    budget = make_budget(tmp_path, daily_budget_usd=0.0002)
    with pytest.raises(BudgetExceeded, match="Daily budget reached"):
        budget.check(0.0003)
    budget.record(120, 60)  # costs about $0.000186
    with pytest.raises(BudgetExceeded):
        budget.check(0.0001)


def test_record_and_usage_add_up(tmp_path):
    budget = make_budget(tmp_path, daily_budget_usd=0.50)
    first = budget.record(120, 60)
    second = budget.record(200, 100)
    usage = budget.usage()
    assert usage["day"] == utc_day()
    assert usage["requests"] == 2
    assert usage["prompt_tokens"] == 320
    assert usage["completion_tokens"] == 160
    assert usage["spent_usd"] == pytest.approx(first + second, abs=1e-6)
    assert usage["budget_usd"] == pytest.approx(0.50)
    assert usage["remaining_usd"] == pytest.approx(0.50 - first - second, abs=1e-6)


def test_remaining_never_goes_below_zero(tmp_path):
    budget = make_budget(tmp_path, daily_budget_usd=0.0001)
    budget.record(120, 60)
    assert budget.usage()["remaining_usd"] == 0.0


def test_spend_is_counted_per_day(tmp_path):
    import sqlite3

    budget = make_budget(tmp_path, daily_budget_usd=0.50)
    budget.record(120, 60)
    with sqlite3.connect(tmp_path / "t.db") as conn:
        conn.execute("UPDATE spend SET day = '2000-01-01'")
    assert budget.spend_today() == {
        "requests": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "spent_usd": 0.0,
    }
