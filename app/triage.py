"""Ask the model to sort one support ticket and draft a reply."""

import json
from dataclasses import dataclass

from .llm import LLMError

CATEGORIES = ("billing", "account", "bug", "how_to", "feature_request", "other")
PRIORITIES = ("low", "normal", "high", "urgent")
MAX_OUTPUT_TOKENS = 300

SYSTEM_PROMPT = """You sort customer support tickets for a small software company.
Answer with one JSON object and nothing else. The object has exactly four keys:
- "category": one of "billing", "account", "bug", "how_to", "feature_request", "other"
  billing: charges, invoices, refunds, plan changes
  account: login, password, email address, two-factor login, account security
  bug: something is broken, crashes, shows a wrong result, or is down
  how_to: how to use a feature that already exists
  feature_request: asking for something that does not exist yet
  other: anything else
- "priority": one of "low", "normal", "high", "urgent"
  urgent: service down, security problem, or lost data
  high: the user cannot do their work, or money is involved
  normal: a normal question or problem
  low: feedback, a nice-to-have, or a feature request
- "summary": one short sentence (20 words or less) about the ticket
- "draft_reply": a polite reply of 2 or 3 sentences. Do not promise refunds, prices, or dates."""


class InvalidResponse(LLMError):
    """The model answered, but not with the JSON we asked for."""


@dataclass(frozen=True)
class Triage:
    category: str
    priority: str
    summary: str
    draft_reply: str


def build_messages(text):
    """The system prompt, then the ticket text."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]


def _extract_json(content):
    """Return the JSON object in the text, also when it is inside a code fence."""
    text = (content or "").strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise InvalidResponse("The model did not return a JSON object.")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as error:
        raise InvalidResponse("The model returned invalid JSON.") from error
    if not isinstance(data, dict):
        raise InvalidResponse("The model returned JSON that is not an object.")
    return data


def parse_response(content):
    """Turn the model's text into a Triage, or raise InvalidResponse."""
    data = _extract_json(content)
    category = data.get("category")
    priority = data.get("priority")
    summary = data.get("summary")
    draft_reply = data.get("draft_reply")
    if category not in CATEGORIES:
        raise InvalidResponse(f"The model returned an unknown category: {category!r}.")
    if priority not in PRIORITIES:
        raise InvalidResponse(f"The model returned an unknown priority: {priority!r}.")
    if not isinstance(summary, str) or not summary.strip():
        raise InvalidResponse("The model did not return a summary.")
    if not isinstance(draft_reply, str) or not draft_reply.strip():
        raise InvalidResponse("The model did not return a draft reply.")
    return Triage(
        category=category,
        priority=priority,
        summary=summary.strip(),
        draft_reply=draft_reply.strip(),
    )


class TriageService:
    """Check the budget, call the model, record the cost, and parse the answer."""

    def __init__(self, llm, budget):
        self.llm = llm
        self.budget = budget

    def triage(self, text):
        """Return (Triage, usage). Raises BudgetExceeded, LLMError, or InvalidResponse."""
        messages = build_messages(text)
        _, _, worst_case = self.budget.estimate(messages, MAX_OUTPUT_TOKENS)
        self.budget.check(worst_case)
        content, used = self.llm.chat(messages, max_tokens=MAX_OUTPUT_TOKENS)
        cost = self.budget.record(used["prompt_tokens"], used["completion_tokens"])
        result = parse_response(content)
        usage = {
            "model": self.llm.model,
            "prompt_tokens": used["prompt_tokens"],
            "completion_tokens": used["completion_tokens"],
            "cost_usd": cost,
        }
        return result, usage
