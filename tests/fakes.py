"""Test doubles, so the tests never call a real model."""

import json


def reply(
    category="bug",
    priority="high",
    summary="The app crashes on the Reports page.",
    draft_reply="Thanks for the report. We are looking into the crash on the Reports page.",
):
    """A valid model answer as JSON text."""
    return json.dumps(
        {
            "category": category,
            "priority": priority,
            "summary": summary,
            "draft_reply": draft_reply,
        }
    )


class FakeLLM:
    """Stands in for LLMClient. Returns queued answers and records the calls."""

    model = "gemini-3.5-flash-lite"

    def __init__(self, *answers, error=None, usage=None):
        self.answers = list(answers)
        self.error = error
        self.usage = usage or {"prompt_tokens": 120, "completion_tokens": 60}
        self.calls = []

    def chat(self, messages, max_tokens=300):
        self.calls.append({"messages": messages, "max_tokens": max_tokens})
        if self.error is not None:
            raise self.error
        content = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return content, dict(self.usage)
