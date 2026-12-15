"""Cost estimates, the price table, and the daily spend limit."""

import math
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DEFAULT_DAILY_BUDGET_USD = 0.50
CHARS_PER_TOKEN = 4  # rule of thumb, used for the estimate before a call

# Paid list prices in USD per 1 million tokens (December 2026).
# Source: https://ai.google.dev/gemini-api/docs/pricing
PRICES_PER_MILLION = {
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS spend (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL
)
"""


class BudgetExceeded(Exception):
    """The request would pass the daily spend limit."""


def utc_day():
    """The current UTC date, for example 2026-12-15."""
    return datetime.now(timezone.utc).date().isoformat()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Budget:
    """Track spending per day in SQLite and stop requests at the daily limit."""

    def __init__(self, model, db_path=None, daily_budget_usd=None):
        self.model = model
        self.path = str(db_path or os.environ.get("TRIAGE_DB") or "triage.db")
        if daily_budget_usd is None:
            daily_budget_usd = float(os.environ.get("DAILY_BUDGET_USD", DEFAULT_DAILY_BUDGET_USD))
        self.daily_budget_usd = float(daily_budget_usd)
        if self.daily_budget_usd < 0:
            raise ValueError("DAILY_BUDGET_USD must be zero or more.")
        self.input_price, self.output_price = self._prices(model)
        with self._connect() as conn:
            conn.execute(SCHEMA)

    @staticmethod
    def _prices(model):
        """USD per 1 million tokens for (input, output)."""
        input_env = os.environ.get("LLM_PRICE_INPUT_PER_M")
        output_env = os.environ.get("LLM_PRICE_OUTPUT_PER_M")
        if input_env and output_env:
            return float(input_env), float(output_env)
        if model in PRICES_PER_MILLION:
            return PRICES_PER_MILLION[model]
        raise ValueError(
            f"No price is known for model {model!r}. Set LLM_PRICE_INPUT_PER_M and "
            "LLM_PRICE_OUTPUT_PER_M (USD per 1 million tokens)."
        )

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path)
        try:
            with conn:  # commit on success, roll back on error
                yield conn
        finally:
            conn.close()

    def cost(self, prompt_tokens, completion_tokens):
        """USD for one call."""
        cost = (
            prompt_tokens * self.input_price / 1_000_000
            + completion_tokens * self.output_price / 1_000_000
        )
        return round(cost, 8)

    def estimate(self, messages, max_tokens):
        """Worst case before a call: (prompt tokens, max output tokens, cost in USD)."""
        prompt_tokens = sum(
            math.ceil(len(message["content"]) / CHARS_PER_TOKEN) + 8 for message in messages
        )
        return prompt_tokens, max_tokens, self.cost(prompt_tokens, max_tokens)

    def spend_today(self):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(prompt_tokens), 0),"
                " COALESCE(SUM(completion_tokens), 0), COALESCE(SUM(cost_usd), 0.0)"
                " FROM spend WHERE day = ?",
                (utc_day(),),
            ).fetchone()
        return {
            "requests": row[0],
            "prompt_tokens": row[1],
            "completion_tokens": row[2],
            "spent_usd": round(row[3], 8),
        }

    def check(self, estimated_cost):
        """Raise BudgetExceeded if this call could pass the daily limit."""
        today = self.spend_today()
        if today["spent_usd"] + estimated_cost > self.daily_budget_usd:
            raise BudgetExceeded(
                f"Daily budget reached: ${today['spent_usd']:.4f} spent of "
                f"${self.daily_budget_usd:.2f}, and this request could cost up to "
                f"${estimated_cost:.4f}. Try again tomorrow."
            )

    def record(self, prompt_tokens, completion_tokens):
        """Save the cost of one call and return it in USD."""
        cost = self.cost(prompt_tokens, completion_tokens)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO spend (created_at, day, model, prompt_tokens,"
                " completion_tokens, cost_usd) VALUES (?, ?, ?, ?, ?, ?)",
                (now_iso(), utc_day(), self.model, prompt_tokens, completion_tokens, cost),
            )
        return cost

    def usage(self):
        """Numbers for GET /usage: requests and spend for today, and what is left."""
        today = self.spend_today()
        return {
            "day": utc_day(),
            "model": self.model,
            "requests": today["requests"],
            "prompt_tokens": today["prompt_tokens"],
            "completion_tokens": today["completion_tokens"],
            "spent_usd": round(today["spent_usd"], 6),
            "budget_usd": self.daily_budget_usd,
            "remaining_usd": round(max(self.daily_budget_usd - today["spent_usd"], 0.0), 6),
        }
