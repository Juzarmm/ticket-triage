"""Request and response models for the API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["billing", "account", "bug", "how_to", "feature_request", "other"]
Priority = Literal["low", "normal", "high", "urgent"]


class TriageRequest(BaseModel):
    """One customer message."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(
        min_length=1,
        max_length=2000,
        description="The customer message",
        examples=["I was charged twice for my November subscription."],
    )


class UsageOut(BaseModel):
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    spent_today_usd: float
    daily_budget_usd: float
    remaining_today_usd: float


class TriageResponse(BaseModel):
    category: Category
    priority: Priority
    summary: str
    draft_reply: str
    usage: UsageOut


class UsageToday(BaseModel):
    day: str
    model: str
    requests: int
    prompt_tokens: int
    completion_tokens: int
    spent_usd: float
    budget_usd: float
    remaining_usd: float
