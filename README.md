# ArgueBetter API

FastAPI backend for conversation practice with Groq LLM and Supabase.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
cp .env.example .env     # fill in values
uvicorn app.main:app --reload --port 8000
```

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

### OpenAPI export

```bash
python scripts/export_openapi.py
```

## Environment

See `.env.example`. Run Supabase migrations from `../arguebetter-frontend/supabase/migrations/` in order: `001` → `002` → `003` → `004_stripe_billing.sql`.

Stripe keys (`STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, price IDs) and `FRONTEND_URL` are required for billing endpoints.

## API

- `GET /health`
- `POST /conversations` — create + briefing + character sheet (consumes 1 credit); optional `difficulty` 1–5
- `POST /conversations` with `retry_of_conversation_id` — same setup + difficulty, new sheet
- `POST /conversations/{id}/messages` — roleplay reply + session metadata (`should_end`, `exchange_count`, …)
- `POST /conversations/{id}/finish` — feedback (requires ≥ 2 exchanges)
- `POST /billing/checkout` — body `{ "interval": "month" | "year" }`, returns `{ "url": string }` (Stripe Checkout)
- `POST /billing/portal` — returns `{ "url": string }` (Stripe Customer Portal; requires existing subscriber)
- `POST /billing/webhook` — Stripe webhooks (signature only, no JWT)

All except `/health` and `/billing/webhook` require `Authorization: Bearer <supabase_jwt>`.

## Billing and entitlements

- **Free:** 2 practice sessions on signup (`handle_new_user` trigger). No monthly refill.
- **Premium:** 20 practice sessions per billing period (stored as `profiles.credits`). On subscribe or renewal, credits are **reset to 20** (not added to the existing balance).
- **Cancellation:** When the subscription ends (`customer.subscription.deleted`), `plan` becomes `free` and `credits` becomes `0`. The welcome 2 credits apply only at signup, not after downgrade.

Plan changes are applied via Stripe webhooks only — checkout does not set `plan = premium` before payment confirms.

### Local Stripe testing

```bash
stripe listen --forward-to localhost:8000/billing/webhook
```

Use test card `4242 4242 4242 4242`. Trigger events with e.g. `stripe trigger checkout.session.completed`.

## Simulation v2

See [docs/BACKEND_SIMULATION_V2.md](docs/BACKEND_SIMULATION_V2.md) for request/response examples, difficulty matrix, and `should_end` semantics.
