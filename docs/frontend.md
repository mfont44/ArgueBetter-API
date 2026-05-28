# Frontend updates for simulation (amount privacy + goal_reached)

This document explains what the **arguebetter-frontend** should implement or verify relative to backend changes. It describes **why** and how it relates to the API — not step-by-step UI code.

## 1. Amount privacy — why the other person said "25€" first

### Backend behavior

- At create, the user's setup may include "25€" in `situation_context` / `goal` (same textarea sent twice). That is fine for briefing and `character_sheet` generation.
- For **each `POST /messages`**, the simulation system prompt:
  - **Redacts** amounts in the practice setup block shown to the model.
  - **KEY_FACTS** describe obligation qualitatively (gas/debt owed) without stating the figure.
  - Instructs the model: do not say specific amounts until the user mentions them in chat.

### What the frontend should do

- **No change required** to the setup form: users can still write amounts in the situation field for their own clarity and for a better briefing.
- **Optional UX copy** (setup step): e.g. "You can include amounts here for your briefing; the other person won't quote them until you bring them up in the chat." This sets expectations and matches backend behavior.
- **Do not** try to fix role inversion in the client by editing assistant text — that remains server-side.

### Relation to API

| API field | Frontend role |
|-----------|----------------|
| `situation_context`, `goal` | Unchanged; may contain amounts |
| `character_sheet` (response) | May still contain qualitative facts; amounts stripped/redacted server-side before simulation |
| `assistant_message` | Should no longer open with a specific € figure unless the user already said it |

---

## 2. Difficulty 3 — less cooperative by default

### Backend behavior

- Difficulty **3** prompt text now requires at least one beat of resistance or a brief excuse before agreeing to pay when the user only opens the topic.
- **Personality tags** affect style only; concession speed is driven by `difficulty` (sent on `POST /conversations`).

### What the frontend should do

- **No API change.** Keep sending `difficulty` 1–5 from the slider.
- **Optional:** Short hint under the slider: "Higher = more pushback before agreement."
- If users pick very cooperative tags (e.g. "Warm") **and** difficulty 3, they should still see some resistance — that is intentional.

---

## 3. `goal_reached` — end when agreement is clear

### Backend behavior

After `POST /messages`, the response may include:

```json
{
  "should_end": true,
  "end_reason": "goal_reached",
  "suggested_user_action": "finish",
  "exchange_count": 3
}
```

Triggered when (typically from **exchange 2** onward) the assistant reply looks like a payment agreement (Bizum, transfer now, etc.) and the last user message accepts.

Other `end_reason` values unchanged: `natural_closure`, `max_exchanges`, `stalemate`.

The backend **does not** call `POST /finish` automatically — only signals the client.

### What the frontend should implement

Implemented in this repo's frontend copy (verify when merging):

1. **`ResolutionModal`** when `end_reason === "goal_reached"`:
   - Message: agreement reached; user can **End practice** or **Continue**.
   - Track how many times this modal was shown for the conversation.
   - On the **3rd** `goal_reached`: show "Practice complete" and **auto-finish** (no Continue) — call `POST /finish` without the extra browser confirm.

2. **`SessionEndBanner`** for other `end_reason` values only (not `goal_reached`), to avoid duplicate CTAs.

3. Types: `EndReason` already includes `goal_reached`; `SendMessageResponse` already maps `should_end` / `end_reason`.

### Relation to API

| Response field | Frontend action |
|----------------|-----------------|
| `should_end: true`, `end_reason: "goal_reached"` | Open resolution modal (or auto-finish on 3rd time) |
| `suggested_user_action: "finish"` | Same as today — leads to `POST /conversations/{id}/finish` |
| `exchange_count` | Optional display; modal logic does not require a minimum of 4 for goal_reached |

### User flow (mermaid)

```mermaid
sequenceDiagram
  participant User
  participant Chat
  participant API as POST_messages
  participant Finish as POST_finish

  User->>Chat: Send message
  Chat->>API: content
  API-->>Chat: goal_reached
  Chat->>User: Modal End or Continue
  User->>Chat: Continue
  Note over Chat: count 1 or 2
  User->>Chat: More messages
  API-->>Chat: goal_reached again
  Chat->>Finish: 3rd time auto finish
```

---

## 4. Checklist for frontend QA

1. Setup with "25€" in situation → first assistant reply should **not** state 25€ if user did not say it.
2. User says amount in chat → assistant may use that amount afterward.
3. Difficulty 3 + debt topic → at least one non-instant-pay reply before agreement.
4. Bizum / payment agreed → modal appears; Continue works twice; third time goes to results.
5. `natural_closure` / `max_exchanges` still show banner (not modal) as before.

---

## 5. Files touched in frontend (reference)

- `src/components/practice/ResolutionModal.tsx` (new)
- `src/components/practice/ChatView.tsx` (goal_reached handling)
- `docs/FRONTEND_SIMULATION_V2.md` (session end section — update when merging)

Backend reference: [BACKEND_SIMULATION_V2.md](./BACKEND_SIMULATION_V2.md), [CHANGELOG.md](../CHANGELOG.md).
