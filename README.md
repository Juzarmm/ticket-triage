# Ticket Triage AI

Sort a customer support ticket with a language model. The app returns a **category**, a **priority**, a one-line **summary**, and a **draft reply**. Every call is costed, and a **daily spend limit** stops the app before the bill can grow.

- Live demo: https://ticket-triage-tnps.onrender.com
- API docs: https://ticket-triage-tnps.onrender.com/docs
- Spend today: https://ticket-triage-tnps.onrender.com/usage

> The live demo runs on a free Render plan. A free cron-job.org schedule and a scheduled job in the [profile repo](https://github.com/Juzarmm/Juzarmm/blob/main/.github/workflows/keep-awake.yml) ping it every 10 minutes from about 08:00 to 15:00 UTC, so it is usually awake in that window. Outside that window it sleeps after 15 minutes without use, and the first load can take about 50 seconds. The database resets when the service restarts.

## What it does

| Category | Priority | What comes back |
| --- | --- | --- |
| `billing`, `account`, `bug`, `how_to`, `feature_request`, `other` | `low`, `normal`, `high`, `urgent` | `category`, `priority`, `summary`, `draft_reply`, and `usage` |

The model is asked for one JSON object with fixed keys. The app checks the answer: an unknown category, an unknown priority, or a missing field is an error, not a guess.

## The cost limit

1. **Before a call:** the app estimates the worst case: the prompt tokens (4 characters per token, plus 8 per message) and the full output limit of 300 tokens. If `spent today + worst case > daily budget`, it refuses with HTTP 429 and never calls the model.
2. **After a call:** the app reads the real token counts from the API response and saves the cost in SQLite. An answer that cannot be parsed still costs money, so it is saved too.
3. **Each UTC day** has its own total. The limit resets at midnight UTC.

Defaults: daily budget `$0.50` (`DAILY_BUDGET_USD`), database `triage.db` (`TRIAGE_DB`).

### Model and prices

Defaults are for the Google Gemini API. It has a free tier and an OpenAI-compatible endpoint, so any OpenAI-compatible provider works with two env vars.

| Setting | Default |
| --- | --- |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` |
| `LLM_API_KEY` | (required, no default) |

Paid list prices in USD per 1 million tokens (December 2026, from [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)):

| Model | Input | Output |
| --- | --- | --- |
| `gemini-3.1-flash-lite` | $0.25 | $1.50 |
| `gemini-3.5-flash-lite` | $0.30 | $2.50 |
| `gemini-3.8-flash` | $0.75 | $3.75 |

The app uses these prices to cost each call, also on the free tier. For any other model, set `LLM_PRICE_INPUT_PER_M` and `LLM_PRICE_OUTPUT_PER_M`. An unknown model without a price fails on start, so a call can never be uncounted.

Free tiers answer HTTP 429 (rate limit) or 503 (high demand) from time to time. The client waits and retries up to 5 times. It uses a `Retry-After` header, the wait time in the error message, or a growing backoff (2, 4, 8, 16 seconds). These failed attempts cost nothing.

## Quick start

You need Python 3.10 or newer and an API key (`LLM_API_KEY`). For the free Gemini key, go to https://aistudio.google.com/apikey.

1. Create a virtual environment with Python's `venv` module and activate it.
2. Install the packages: `pip install -r requirements-dev.txt`
3. Set `LLM_API_KEY` in your shell or in a `.env` file. Never commit a key.
4. Start the server: `uvicorn app.main:app --reload`
5. Open http://127.0.0.1:8000, or http://127.0.0.1:8000/docs for the API.

Without `LLM_API_KEY` the page still loads, and `/triage` returns HTTP 503 with a clear message.

| Env var | Default | Use |
| --- | --- | --- |
| `LLM_API_KEY` | none | API key for the model provider |
| `LLM_BASE_URL` | Gemini OpenAI-compatible URL | Provider endpoint |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Model name |
| `LLM_PRICE_INPUT_PER_M` | from the price table | USD per 1M input tokens |
| `LLM_PRICE_OUTPUT_PER_M` | from the price table | USD per 1M output tokens |
| `DAILY_BUDGET_USD` | `0.50` | Daily spend limit in USD |
| `TRIAGE_DB` | `triage.db` | SQLite file for the spend log |

## API

### `POST /triage`

```bash
curl -s http://127.0.0.1:8000/triage \
  -H 'Content-Type: application/json' \
  -d '{"text": "I was charged twice for my November subscription. Please look at my invoice."}'
```

Real answer from the live demo:

```json
{
  "category": "billing",
  "priority": "high",
  "summary": "The customer was charged twice for their November subscription and requested an invoice review.",
  "draft_reply": "Thank you for reaching out to us about this charge. I have forwarded your account details to our billing team to investigate the duplicate charge on your invoice. We will review this and follow up with you as soon as possible.",
  "usage": {
    "model": "gemini-3.5-flash-lite",
    "prompt_tokens": 275,
    "completion_tokens": 92,
    "cost_usd": 0.0003125,
    "spent_today_usd": 0.000313,
    "daily_budget_usd": 0.5,
    "remaining_today_usd": 0.499688
  }
}
```

`text` is required, 1 to 2000 characters. Extra fields are rejected.

### `GET /usage`

Today's requests, tokens, spend, budget, and what is left:

```json
{"day": "2026-12-15", "model": "gemini-3.5-flash-lite", "requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "spent_usd": 0.0, "budget_usd": 0.5, "remaining_usd": 0.5}
```

### Errors

| Code | When |
| --- | --- |
| 422 | `text` is empty, too long, or missing |
| 429 | The call could pass the daily budget. The model is not called. |
| 502 | The model API failed (after retries), or the answer was not the JSON we asked for |
| 503 | `LLM_API_KEY` is not set |

`GET /health` returns `{"status": "ok"}`. `GET /docs` has the interactive API docs.

## Eval

`evals/tickets.jsonl` has 30 labeled tickets: every category, every priority, and 6 harder ones that use other words (for example "My card was billed two times" instead of "charged twice").

The keyword baseline (`app/baseline.py`) uses plain word matching. It is the simple method the model must beat.

Run it (use `--delay 4` on a free tier to stay under the rate limit):

```bash
python -m app.evaluate --delay 4
python -m app.evaluate --baseline-only
```

Real result (December 15, 2026, model `gemini-3.5-flash-lite`, 30 tickets, all 30 calls valid):

| Method | Valid | Category | Priority | Both | Cost |
| --- | --- | --- | --- | --- | --- |
| keyword rules | 100.0% | 80.0% | 80.0% | 73.3% | - |
| `gemini-3.5-flash-lite` | 100.0% | 100.0% | 93.3% | 93.3% | $0.0087 |

The model got all 30 categories right and 28 of 30 priorities right. One ticket cost about $0.00029, so the whole 30-ticket eval cost less than one cent.

Notes:
- The first run without `--delay` lost some calls to free-tier 429 and 503 answers. That is why the client now retries, and why the eval has `--delay`.
- A small eval like this is a smoke test. It shows the app works end to end and gives a number to compare against, not a guarantee for real tickets.
- `--json` prints the raw report. `--file` and `--limit` let you use your own tickets.

## Tests

```bash
python -m pytest -q
```

60 tests, with no real model call: the tests use a fake model client, a fake HTTP layer, and temporary databases. They cover the API, the triage parsing, the budget limit, the retry logic, the keyword baseline, and the eval scoring. CI runs the tests and the keyword baseline eval on every push (`.github/workflows/tests.yml`).

## Limits

- The draft reply can be wrong or too generic. A person should read it before it is sent.
- The demo has no login. Anyone with the link can use the daily budget.
- The live demo uses a SQLite file on the free Render plan, so spend and the budget reset when the service restarts or redeploys.
- The free-tier model can still fail after 5 retries. The API then returns 502.

## Layout

```
app/
  main.py       FastAPI app: /, /health, /usage, /triage
  page.py       One-page demo (HTML + a little JS)
  models.py     Request and response models (pydantic)
  triage.py     Prompt, JSON parsing, TriageService
  llm.py        Chat completions client with retries (stdlib only)
  budget.py     Price table, cost, daily limit (SQLite)
  baseline.py   Keyword rules for comparison
  evaluate.py   Eval runner and report
evals/
  tickets.jsonl 30 labeled tickets
tests/          60 tests with fakes
```

MIT License. See [LICENSE](LICENSE).
