# Backend: Simulation v2

Conversation simulation with persistent difficulty, immutable character sheets, anti-loop prompts, and session metadata on each message.

## Database migration

Apply after `001_initial_schema.sql` and `002_practice_sessions.sql`:

`../arguebetter-frontend/supabase/migrations/003_simulation_v2.sql`

Adds to `conversations`:

| Column | Type | Notes |
|--------|------|--------|
| `difficulty` | SMALLINT 1–5 | Default 3 |
| `character_sheet` | JSONB | Generated at create; immutable per attempt |
| `conversation_summary` | TEXT | Reserved for v1.1 rolling summary |
| `language` | TEXT | UI/output language for briefing and feedback: `ca`, `es`, or `en` (default `en`). Migration in frontend repo. |

## POST /conversations

### Request (new fields)

```json
{
  "category": "work_career",
  "title": "...",
  "situation_context": "...",
  "goal": "...",
  "desired_tone": "calm",
  "other_person_role": "Manager",
  "other_person_profile": "...",
  "personality_tags": ["Cold"],
  "difficulty": 3,
  "language": "ca"
}
```

- `difficulty`: optional integer 1–5, default **3**. Out of range → **422**.
- `language`: optional `"ca"` | `"es"` | `"en"`, default **`en`**. Drives briefing and feedback output language. Retry copies the value from the source conversation; `POST /finish` reads it from the stored row (no request body field).

### Response (additive)

```json
{
  "conversation_id": "uuid",
  "briefing": {
    "summary": "...",
    "objective": "...",
    "risks": ["..."],
    "key_points": ["..."],
    "suggested_opener": "..."
  },
  "credits_remaining": 1,
  "difficulty": 3,
  "character_sheet": {
    "display_name": "Manager",
    "role": "Manager",
    "traits": ["Cold"],
    "profile_summary": "...",
    "motivation_one_liner": "...",
    "speech_style": "...",
    "likely_objections": ["..."],
    "red_lines": ["..."],
    "de_escalation_triggers": ["..."],
    "forbidden_inventions": ["..."],
    "user_goal_one_liner": "User wants to be repaid 20€ for gas",
    "other_person_obligations": ["Owes the user 20€ for gas"],
    "who_owes_whom": "Other person owes user 20€",
    "key_facts": ["Friend owes user 20€", "User is requesting repayment"]
  }
}
```

Role-anchoring fields (`key_facts`, `who_owes_whom`, etc.) are generated at create and injected on every message. See [BACKEND_ROLE_ANCHORING.md](../arguebetter-frontend/docs/BACKEND_ROLE_ANCHORING.md) (frontend copy) for semantics.

Briefing and `character_sheet` are generated in one structured LLM call at create, then **normalized** (`normalize_character_sheet`) if the LLM returns weak facts (duplicate setup text, empty obligations). Retry copies setup and **difficulty**, but **regenerates** `character_sheet` (see retry doc).

When `situation_context` and `goal` are identical (frontend sends the same textarea twice), normalization and prompts treat them as one source.

## POST /conversations/{id}/messages

### Simulation prompt (each turn)

- One merged `system` message: identity + KEY_FACTS + character profile (slim JSON) + deduped setup + behavior (difficulty, anti-loop subordinate to facts).
- User factual corrections are appended to `character_sheet.key_facts` in the database.
- Context trimming (`fit_messages`) drops old dialogue before dropping system content.

### Amount privacy (other person's knowledge)

- The other person must not **say** specific amounts until the user states them in chat. Setup text in the simulation prompt has amounts redacted; `key_facts` avoid euro figures from setup (obligation direction only).
- Create/feedback still see full setup for sheet generation.

### Session end: `goal_reached`

- From **exchange 2**, the simulation LLM returns JSON `{ "reply", "agreement_reached" }` in the same completion as the in-character message (no extra API call).
- Response includes `should_end: true`, `end_reason: "goal_reached"` when `agreement_reached` is true **or** regex payment heuristics match (Bizum, transfer, sending now, etc.) as a fallback.
- `agreement_reached` is true when the other person clearly commits in `reply` to what the user asked for in the dialogue (concrete action, outcome, or timing) — e.g. payment agreed, material return scheduled, not vague “I'll think about it”.
- Frontend should show a resolution modal (see `docs/frontend.md` in this repo).

### Response (backward compatible)

Existing fields unchanged. Added:

```json
{
  "assistant_message": "...",
  "message_id": "uuid",
  "turn_count": 6,
  "exchange_count": 3,
  "should_end": false,
  "end_reason": null,
  "suggested_user_action": null
}
```

| Field | Description |
|-------|-------------|
| `turn_count` | User + assistant messages in this attempt, excluding briefing JSON |
| `exchange_count` | User messages after briefing (completed pairs after this reply) |
| `should_end` | Hint to show “finish” CTA; never auto-calls `/finish` |
| `end_reason` | `natural_closure` \| `max_exchanges` \| `stalemate` \| `goal_reached` \| null |
| `suggested_user_action` | `"finish"` when `should_end` is true |

### Rules

- `should_end` is **false** while `exchange_count` &lt; 4 (except forced max and `goal_reached` from exchange 2).
- Soft cap: at `exchange_count` ≥ 12 before generation, the model gets a **closing** prompt; response sets `should_end=true`, `end_reason=max_exchanges` (backend rule; overrides `goal_reached`).
- Loop detection on last two assistant replies → inject `LOOP_DETECTED` instruction; may set `end_reason=stalemate` (backend only).
- Natural closure phrases in the assistant reply can set `should_end` when `exchange_count` ≥ 4 (backend regex).

## Difficulty matrix (1–5)

| Level | Behavior |
|-------|----------|
| 1 Easy | Listens, clarifies, concedes when user is reasonable |
| 2 | Light resistance, then opens doors |
| 3 Default | Balanced pushback with possible progression |
| 4 | Reticent, changes topic, asks for proof |
| 5 Hard | Very defensive; must still allow partial concession / postpone after 2–3 respectful user turns |

## POST /conversations/{id}/finish

Unchanged request. New guard: **400** if `exchange_count` &lt; 2 (`Need at least 2 exchanges before feedback`).

## Manual checklist

- [ ] Difficulty 1: other person concedes earlier
- [ ] Difficulty 5: high resistance but closure before message 12
- [ ] No invented biography (kids, divorce, etc.) when absent from setup
- [ ] Repetitive chat: tactic change or closure after several turns
- [ ] `should_end` only when sensible; frontend shows CTA, no auto-finish

## OpenAPI

Regenerate after model changes:

```bash
python scripts/export_openapi.py
```

Committed snapshot: `openapi.json` at repo root.
