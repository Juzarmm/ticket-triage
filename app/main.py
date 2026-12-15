"""Ticket Triage AI: sort support tickets with a language model, under a daily cost limit."""

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from .budget import Budget, BudgetExceeded
from .llm import LLMClient, LLMError, LLMNotConfigured
from .models import TriageRequest, TriageResponse, UsageOut, UsageToday
from .page import PAGE
from .triage import InvalidResponse, TriageService


def create_app(llm=None, budget=None, db_path=None, daily_budget_usd=None):
    """Build the app. Tests pass a fake model client and a temporary database."""
    llm = llm if llm is not None else LLMClient()
    if budget is None:
        budget = Budget(llm.model, db_path=db_path, daily_budget_usd=daily_budget_usd)
    service = TriageService(llm, budget)

    app = FastAPI(
        title="Ticket Triage AI",
        version="1.0.0",
        description=(
            "Sort support tickets with a language model: category, priority, summary, "
            "and a draft reply. Every call is costed and the daily spend is capped."
        ),
    )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home():
        return PAGE

    @app.get("/health", tags=["meta"])
    def health():
        return {"status": "ok"}

    @app.get("/usage", response_model=UsageToday, tags=["meta"])
    def usage():
        return budget.usage()

    @app.post("/triage", response_model=TriageResponse, tags=["triage"])
    def triage(payload: TriageRequest):
        try:
            result, usage_info = service.triage(payload.text)
        except BudgetExceeded as error:
            raise HTTPException(status_code=429, detail=str(error))
        except LLMNotConfigured as error:
            raise HTTPException(status_code=503, detail=str(error))
        except (InvalidResponse, LLMError) as error:
            raise HTTPException(status_code=502, detail=str(error))
        today = budget.usage()
        return {
            "category": result.category,
            "priority": result.priority,
            "summary": result.summary,
            "draft_reply": result.draft_reply,
            "usage": {
                **usage_info,
                "spent_today_usd": today["spent_usd"],
                "daily_budget_usd": today["budget_usd"],
                "remaining_today_usd": today["remaining_usd"],
            },
        }

    return app


app = create_app()
