"""Run the eval set: how often are the category and the priority right, and what does it cost?

Usage:
    python -m app.evaluate
    python -m app.evaluate --baseline-only
    python -m app.evaluate --file evals/tickets.jsonl --limit 10
"""

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .baseline import classify as classify_keywords
from .budget import Budget, BudgetExceeded
from .llm import LLMClient, LLMError, LLMNotConfigured
from .triage import TriageService

DEFAULT_FILE = "evals/tickets.jsonl"


@dataclass(frozen=True)
class EvalTicket:
    text: str
    category: str
    priority: str


def load_tickets(path):
    """Read a JSONL file with {"text": ..., "category": ..., "priority": ...} lines."""
    tickets = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
            tickets.append(EvalTicket(text=item["text"], category=item["category"], priority=item["priority"]))
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise ValueError(f"{path}:{line_number}: bad ticket line") from error
    return tickets


def score(tickets, predictions):
    """Count correct answers. A prediction is (category, priority) or None for a failed call."""
    total = len(tickets)
    valid = category_right = priority_right = both_right = 0
    for ticket, prediction in zip(tickets, predictions):
        if prediction is None:
            continue
        category, priority = prediction
        valid += 1
        if category == ticket.category:
            category_right += 1
        if priority == ticket.priority:
            priority_right += 1
        if category == ticket.category and priority == ticket.priority:
            both_right += 1
    return {
        "count": total,
        "valid": valid / total if total else 0.0,
        "category": category_right / total if total else 0.0,
        "priority": priority_right / total if total else 0.0,
        "both": both_right / total if total else 0.0,
    }


def run_llm(tickets, llm, budget, delay=0.0):
    """Ask the model about every ticket. Return (predictions, spent_usd, errors)."""
    service = TriageService(llm, budget)
    predictions = []
    errors = []
    spent_before = budget.spend_today()["spent_usd"]
    for ticket in tickets:
        try:
            result, _ = service.triage(ticket.text)
        except LLMError as error:
            predictions.append(None)
            errors.append(str(error))
            continue
        predictions.append((result.category, result.priority))
        if delay:
            time.sleep(delay)
    # Read the spend from the budget: a failed answer still costs money.
    spent = round(budget.spend_today()["spent_usd"] - spent_before, 6)
    return predictions, spent, errors


def evaluate(tickets, llm=None, budget=None, delay=0.0):
    """Score keyword rules always, and the model too when an llm client is given."""
    tickets = list(tickets)
    keyword_predictions = [classify_keywords(ticket.text) for ticket in tickets]
    report = {"keyword": score(tickets, keyword_predictions)}
    if llm is not None:
        predictions, spent, errors = run_llm(tickets, llm, budget, delay=delay)
        llm_report = score(tickets, predictions)
        llm_report["cost_usd"] = spent
        llm_report["errors"] = errors
        report["llm"] = llm_report
    return report


def format_report(report, model=None):
    count = report["keyword"]["count"]
    lines = [f"{count} tickets" + (f", model {model}" if model else ""), ""]
    lines.append(f"{'Method':<10} {'Valid':>7} {'Category':>9} {'Priority':>9} {'Both':>7} {'Cost':>10}")
    for name, method in report.items():
        cost = f"${method['cost_usd']:.4f}" if "cost_usd" in method else "-"
        lines.append(
            f"{name:<10} {method['valid']:>6.1%} {method['category']:>9.1%}"
            f" {method['priority']:>9.1%} {method['both']:>7.1%} {cost:>10}"
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ticket-triage-eval",
        description="Measure category and priority accuracy on the eval set, and the cost of each call.",
    )
    parser.add_argument("--file", default=DEFAULT_FILE, help="JSONL file with tickets and correct answers")
    parser.add_argument("--limit", type=int, default=None, help="only use the first N tickets")
    parser.add_argument("--baseline-only", action="store_true", help="score keyword rules, skip the model")
    parser.add_argument("--json", action="store_true", help="print the raw report as JSON")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="seconds to wait between model calls (use 4 on a free tier)",
    )
    args = parser.parse_args(argv)
    try:
        tickets = load_tickets(args.file)
        if args.limit is not None:
            tickets = tickets[: args.limit]
        if args.baseline_only:
            report = evaluate(tickets)
            model = None
        else:
            llm = LLMClient()
            budget = Budget(llm.model)
            report = evaluate(tickets, llm=llm, budget=budget, delay=args.delay)
            model = llm.model
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(format_report(report, model))
        return 0
    except (FileNotFoundError, ValueError, BudgetExceeded, LLMNotConfigured) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
