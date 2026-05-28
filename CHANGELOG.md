# Changelog

## Unreleased

### Amount privacy, difficulty 3, goal_reached closure

- Other person must not state specific money amounts until the user mentions them in chat; setup amounts redacted in simulation prompt; `key_facts` normalization no longer injects euro figures from setup.
- Difficulty 3 requires at least one beat of resistance before agreeing to pay when the user only opens the topic.
- `goal_reached` end reason when payment agreement detected (from exchange 2); frontend shows resolution modal (continue twice, then auto-finish).

### Simulation role anchoring (post 20€ debt regression diagnosis)

- **Character sheet normalization** after weak LLM extraction at create and on message when sheet is weak: dedupe `key_facts`, rebuild bullets from setup heuristics, infer `other_person_obligations`, shorten `user_goal_one_liner`. Inspected production sheet had empty `who_owes_whom` and duplicate setup copies in `key_facts` — not a systematic inversion.
- **Merged system prompt** per turn: identity + immutable facts + KEY_FACTS before negotiation/ANTI_LOOP; slim character JSON; single deduped practice setup (frontend duplicate `goal` / `situation_context` handled).
- **`fit_messages`** preserves all leading `system` messages; trims dialogue first.
- **User factual corrections** appended to `character_sheet.key_facts` in DB (`User correction (confirmed): …`).
- **Briefing** summary/objective/key_points included in simulator history (compact).
- Simulation **temperature** 0.7 (retry 0.65).
- Tests: normalize, fit_messages, validation, gas-money regression flow.
