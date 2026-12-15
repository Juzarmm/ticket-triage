"""Keyword rules: a simple baseline to compare the model against."""

import re

CATEGORY_KEYWORDS = (
    ("billing", ("bill", "invoice", "charge", "charged", "refund", "payment", "receipt", "plan", "price")),
    ("account", ("password", "login", "log in", "sign in", "reset", "two-factor", "email address", "account", "hacked")),
    ("bug", ("crash", "crashes", "error", "broken", "bug", "blank", "wrong", "down", "does not work", "fails")),
    ("how_to", ("how do i", "how can i", "how to", "where is", "where do i", "guide", "setting")),
    ("feature_request", ("would be nice", "please add", "can you add", "feature", "support for", "wish")),
)

URGENT_WORDS = ("down", "outage", "hacked", "security", "lost data", "data loss", "all users")
HIGH_WORDS = ("charged twice", "refund", "charged", "cannot", "can't", "crashed", "crashes", "blank", "before friday", "deadline")
LOW_WORDS = ("would be nice", "please add", "can you add", "no rush", "great job", "loves", "hiring", "office")


def _has(text, words):
    return any(re.search(rf"\b{re.escape(word)}\b", text) for word in words)


def classify(text):
    """Return (category, priority) from simple word matching."""
    lowered = text.lower()
    category = "other"
    for name, words in CATEGORY_KEYWORDS:
        if _has(lowered, words):
            category = name
            break
    priority = "normal"
    if _has(lowered, URGENT_WORDS):
        priority = "urgent"
    elif _has(lowered, HIGH_WORDS):
        priority = "high"
    elif _has(lowered, LOW_WORDS):
        priority = "low"
    return category, priority
