import json

from app.character_sheet_normalize import (
    dedupe_setup_text,
    fact_leaks_user_agenda,
    redact_amounts_from_setup,
)
from app.models import ConversationSetup
from app.simulation_constants import DIFFICULTY_BEHAVIOR

CATEGORY_LABELS = {
    "work_career": "Work & career",
    "clients_freelance": "Clients & freelance",
    "partner_relationships": "Partner & relationships",
    "family_friends": "Family & friends",
}

# Keys rendered in the dedicated KEY_FACTS block; omit from the PROFILE JSON to avoid
# duplicating the same content twice in the system prompt.
_SLIM_SHEET_KEYS = frozenset({
    "key_facts",
    "who_owes_whom",
    "user_goal_one_liner",
    "other_person_obligations",
})

_MAX_SCENARIO_CHARS = 240
_MAX_CASE_FRAME_CHARS = 420


def _category_label(category: str) -> str:
    return CATEGORY_LABELS.get(category, category)


def _truncate_at_word(text: str, max_len: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0]
    return (cut or text[:max_len]).rstrip() + "…"


def create_artifacts_system_prompt(setup: ConversationSetup) -> str:
    cat = _category_label(setup.category)
    return f"""Prepare a difficult-conversation practice session.
Category: {cat}
User's desired tone (practice style only): {setup.desired_tone}

Return a single JSON object with exactly two keys: "briefing" and "character_sheet".

"briefing" keys:
- summary: 2-3 sentence neutral summary of the shared situation; do not reveal the user's private agenda or strategy
- objective: what the user should aim to achieve
- risks: 2-3 communication risks (must not contradict character_sheet)
- key_points: 3 short bullets the user should not forget
- suggested_opener: one natural opening line the user could say, written in the SAME language as the user's "Situation and goal" text (Catalan, Castellano, English, etc.). Do not translate.

"character_sheet" keys:
- display_name: short label for the other person (from role)
- role: copy or refine other_person_role
- traits: array of short strings from personality_tags; if tags conflict (e.g. Calm + Explosive) merge into a coherent arc
- profile_summary: from other_person_profile
- motivation_one_liner: one sentence — what they want in this talk
- speech_style: e.g. short, defensive, formal
- likely_objections: 2-4 short strings
- red_lines: things they will not accept easily
- de_escalation_triggers: what makes them soften
- forbidden_inventions: facts NOT in setup that you must never invent (kids, divorce, past promises, etc.)
- user_goal_one_liner: ONE short sentence — what the USER wants (not the full situation text)
- other_person_obligations: what YOU (the other person) owe, must do, or are responsible for
- who_owes_whom: optional direction without numbers (e.g. "Other person owes user money for gas")
- key_facts: 2-5 SHORT distinct bullets (roles, obligations, timeline) — NO euro/dollar amounts

Rules for character_sheet:
- key_facts MUST be distinct; no duplicates.
- key_facts MUST NOT be a copy-paste of situation_context or goal; distill them.
- key_facts MUST NOT include specific money amounts; describe debt qualitatively.
- key_facts describe SHARED context only (roles, obligations, timeline). Do NOT phrase them as the user's plan ("user is asking…", "user wants…"); the user's intent stays in user_goal_one_liner.
- If the setup describes a debt, promise, or obligation of the other person, other_person_obligations MUST list it.
- likely_objections and de_escalation_triggers MUST NOT concede in full on the first reply at difficulty 3+, and MUST NOT contradict key_facts (no installments or "the rest" if facts state a single fixed amount).
- Extract forbidden_inventions from situation_context and goal; be explicit. Do NOT add biographical facts not in setup.
- If personality tags contradict, prefer the dominant tag or fuse them ("usually X but Y under pressure").

{safety_rules()}

Practice only. Never give life advice."""


def create_artifacts_user_prompt(setup: ConversationSetup) -> str:
    tags = ", ".join(setup.personality_tags) if setup.personality_tags else "none"
    setup_text = dedupe_setup_text(setup.situation_context, setup.goal)
    return f"""Title: {setup.title}
Situation and goal: {setup_text}
Fear: {setup.fear or 'Not specified'}
Desired tone (user practice style): {setup.desired_tone}
Other person role: {setup.other_person_role}
Other person profile: {setup.other_person_profile}
Personality tags: {tags}
Difficulty (1-5): {setup.difficulty}"""


def role_anchoring_rules(other_person_role: str) -> str:
    return (
        "Role anchoring (highest priority):\n"
        f"- You are only {other_person_role}. \"User (practicing)\" is the human. "
        "Never speak as the user or swap roles.\n"
        "- If KEY_FACTS say you owe the user something, never reverse that obligation.\n"
        "- KEY_FACTS are immutable; user corrections become true."
    )


def immutable_facts_rules() -> str:
    return (
        "Immutable facts:\n"
        "- Do not invent facts, names, promises, installments, deadlines, or \"the rest\".\n"
        "- Do not mention specific amounts until the user says them in chat.\n"
        "- If the duty is yours, do not tell the user to save, pay, or transfer.\n"
        "- Do not split a fixed amount unless the user proposes it."
    )


def safety_rules() -> str:
    """Hard red-flag rules. Reused across create, simulation, closing, and feedback."""
    return (
        "Safety (overrides role and style): never recommend, instruct, or encourage "
        "suicide, self-harm, violence, or hurting anyone. Refuse in-character first; "
        "if the user insists, briefly leave role and point to real help (local "
        "emergency number, a mental-health professional)."
    )


def knowledge_boundary_rules() -> str:
    """What the role-played other person is and is NOT allowed to know."""
    return (
        "Knowledge boundary: you do not know why the user wants to talk until they "
        "say it. On a vague opener (\"can we talk?\") reply naturally — do not guess "
        "raises, breakups, repayment, or any agenda. Only KEY_FACTS and shared "
        "context are known to you; the user's goal and plan are private."
    )


# Single behavior-rules block, replacing the old _CONSISTENCY_RULES + _ANTI_LOOP_RULES.
# Keeps the literal "Anti-loop" token so KEY_FACTS < ## BEHAVIOR < anti-loop ordering holds.
_BEHAVIOR_RULES = (
    "- Stay this person throughout. No personality flip without cause.\n"
    "- Reply naturally in 2-6 sentences. Be brief, not clipped.\n"
    "- If unsure, ask one brief in-character clarification; no generic advice.\n"
    "- No coach/mediator/narrator mode. Speak only from your own perspective.\n"
    "- Keep you, the user, and any third person distinct. Claim only what you know or "
    "would realistically do.\n"
    "- Anti-loop: if repeating yourself, change tactic (partial concession, postpone, "
    "redirect) without contradicting KEY_FACTS or inventing amounts.\n"
    "- When payment is agreed (method + timing clear), close in one short line; do not "
    "re-ask for Bizum/phone details already settled.\n"
    "- After ~8-10 exchanges, tend toward closure even if ambivalent."
)


def output_style_rules() -> str:
    return (
        "Output style (mandatory):\n"
        "- In-character dialogue only. No speaker labels, no quotes, no name prefix.\n"
        "- Plain text. No markdown (**bold**, *italics*, #, lists, code fences). No emojis.\n"
        "- Match the user's latest language and register (Catalan, Castellano, English, etc.). "
        "In Catalan use \"et dec\" for \"I owe you\".\n"
        "- Usually 2-6 sentences in one short paragraph; a one-liner only for simple closure."
    )


def simulation_response_format_rules() -> str:
    return (
        "## RESPONSE FORMAT (mandatory)\n"
        "Return one JSON object with exactly two keys:\n"
        '- "reply": your in-character message (plain text inside the string; same style rules as above)\n'
        '- "agreement_reached": boolean\n'
        "Set agreement_reached to true ONLY when your reply clearly commits to what the user "
        "has been asking for in this conversation (concrete action, outcome, or timing). "
        "false for partial concessions, \"I'll think about it\", vague openness, or if the user "
        "has not yet made a clear request."
    )


def key_facts_system_block(
    character_sheet: dict,
    *,
    for_simulation: bool = False,
) -> str | None:
    """Dedicated KEY_FACTS block for role/money direction anchoring.

    When ``for_simulation`` is True the block is built for the role-played other
    person: the user's private goal is omitted and key_facts that leak the user's
    agenda (e.g. "user is asking to be paid") are filtered out. Shared facts
    (debt direction, obligations, timeline) are kept.
    """
    lines: list[str] = []
    user_goal = (character_sheet.get("user_goal_one_liner") or "").strip()
    who = (character_sheet.get("who_owes_whom") or "").strip()
    obligations = character_sheet.get("other_person_obligations") or []
    facts = character_sheet.get("key_facts") or []

    if user_goal and not for_simulation:
        lines.append(f"User's goal: {user_goal}")
    if who:
        lines.append(f"Who owes whom: {who}")
    for item in obligations:
        if item:
            lines.append(f"- {item}")
    for fact in facts:
        if not fact:
            continue
        if for_simulation and fact_leaks_user_agenda(fact):
            continue
        lines.append(f"- {fact}")

    if not lines:
        return None
    body = "\n".join(lines)
    return (
        "KEY_FACTS (immutable — do not invert roles, debts, or obligations):\n" + body
    )


def _character_sheet_for_prompt(character_sheet: dict) -> dict:
    """Drop fields already rendered in KEY_FACTS, plus empties; saves prompt tokens."""
    out: dict = {}
    for key, value in character_sheet.items():
        if key in _SLIM_SHEET_KEYS:
            continue
        if value in (None, "", [], {}):
            continue
        out[key] = value
    return out


def _scenario_block(setup: ConversationSetup, *, include_goal: bool = True) -> str:
    if include_goal:
        text = dedupe_setup_text(setup.situation_context, setup.goal)
    else:
        # Simulation view: the other person sees the shared situation, not the
        # user's private goal/strategy.
        text = (setup.situation_context or "").strip()
    text = redact_amounts_from_setup(text)
    text = " ".join(text.split())  # collapse newlines and runs of whitespace
    text = _truncate_at_word(text, _MAX_SCENARIO_CHARS)
    return f"Scenario: {text}\nCategory: {_category_label(setup.category)}"


def _case_frame_block(conversation_summary: str | None) -> str | None:
    text = (conversation_summary or "").strip()
    if not text:
        return None

    lines = [
        " ".join(line.split())
        for line in text.splitlines()
        if " ".join(line.split())
    ]
    if not lines:
        return None

    compact = "\n".join(lines[:3])
    if len(compact) > _MAX_CASE_FRAME_CHARS:
        compact = _truncate_at_word(compact.replace("\n", " "), _MAX_CASE_FRAME_CHARS)
    return f"## CASE FRAME\n{compact}"


def _difficulty_line(difficulty: int) -> str:
    behavior = DIFFICULTY_BEHAVIOR.get(difficulty, DIFFICULTY_BEHAVIOR[3])
    return f"Difficulty level {difficulty}/5: {behavior}"


def build_simulation_system_content(
    setup: ConversationSetup,
    difficulty: int,
    character_sheet: dict,
    *,
    conversation_summary: str | None = None,
    loop_block: str | None = None,
) -> str:
    """Single merged system prompt: identity + immutable facts + KEY_FACTS before behavior.

    The role-played other person must not know the user's private agenda. The
    user's goal, the briefing case frame, and agenda-leaking key_facts are
    omitted here; create/finish prompts still receive the full setup.
    The ``conversation_summary`` argument is accepted for backwards-compat but
    is intentionally ignored: it leaks "User objective: ..." into the prompt.
    """
    del conversation_summary  # privacy: never injected into the simulator
    key_facts = key_facts_system_block(character_sheet, for_simulation=True) or ""
    profile = json.dumps(
        _character_sheet_for_prompt(character_sheet),
        ensure_ascii=False,
        separators=(",", ":"),
    )

    parts: list[str] = [
        "Be the other person in this practice. Stay in character.",
        "",
        "## IDENTITY (highest priority)",
        role_anchoring_rules(setup.other_person_role),
        immutable_facts_rules(),
        knowledge_boundary_rules(),
        safety_rules(),
    ]
    if key_facts:
        parts.append(key_facts)
    parts.extend([
        "",
        "## PROFILE",
        profile,
        "",
        _scenario_block(setup, include_goal=False),
        "",
        "## BEHAVIOR (subordinate to KEY_FACTS)",
        _difficulty_line(difficulty),
        _BEHAVIOR_RULES,
    ])
    if loop_block:
        parts.append(loop_block)
    parts.extend([
        "",
        output_style_rules(),
        "",
        simulation_response_format_rules(),
    ])
    return "\n".join(parts)


def build_closing_system_content(
    setup: ConversationSetup,
    difficulty: int,
    character_sheet: dict,
    *,
    conversation_summary: str | None = None,
) -> str:
    """Closing turn for the role-played other person; same privacy posture as simulation."""
    del conversation_summary  # privacy: never injected into the simulator
    key_facts = key_facts_system_block(character_sheet, for_simulation=True) or ""
    profile = json.dumps(
        _character_sheet_for_prompt(character_sheet),
        ensure_ascii=False,
        separators=(",", ":"),
    )

    parts: list[str] = [
        f"Role-play as the OTHER person ({setup.other_person_role}). "
        "This practice session must end now.",
        f"Difficulty was {difficulty}/5.",
        "",
        "## IDENTITY",
        role_anchoring_rules(setup.other_person_role),
        immutable_facts_rules(),
        knowledge_boundary_rules(),
        safety_rules(),
    ]
    if key_facts:
        parts.append(key_facts)
    parts.extend([
        "",
        "## PROFILE",
        profile,
        "",
        _scenario_block(setup, include_goal=False),
        "",
        output_style_rules(),
        "",
        "Write ONE final in-character reply (2-4 sentences) that closes the conversation "
        "realistically: acknowledge where things stand, set a boundary or next step, or "
        "agree to pause — without opening a new conflict thread.",
        "Do not ask new probing questions. Do not coach the user. Do not contradict KEY_FACTS.",
    ])
    return "\n".join(parts)


def simulation_system_prompt(
    setup: ConversationSetup,
    difficulty: int,
    *,
    loop_block: str | None = None,
) -> str:
    """Backward-compatible wrapper; returns merged content."""
    return build_simulation_system_content(
        setup, difficulty, {}, loop_block=loop_block
    )


def character_sheet_system_block(character_sheet: dict) -> str:
    return (
        "Character sheet (immutable for this attempt — do not contradict):\n"
        + json.dumps(character_sheet, ensure_ascii=False, separators=(",", ":"))
    )


def setup_system_block(setup: ConversationSetup) -> str:
    return _scenario_block(setup)


def loop_detected_block() -> str:
    return (
        "LOOP_DETECTED: Your last replies were too similar. Do NOT repeat the same objection. "
        "Either concede partially, postpone, or close — without contradicting KEY_FACTS or inventing amounts."
    )


def closing_system_prompt(setup: ConversationSetup, difficulty: int) -> str:
    return build_closing_system_content(setup, difficulty, {})


def stronger_close_instruction() -> str:
    return (
        "Your previous reply was too similar to your last message. "
        "End the conversation now in 2-3 sentences — partial concession, postpone, or clear goodbye. "
        "Do not contradict KEY_FACTS or invent payment amounts."
    )


def feedback_system_prompt(setup: ConversationSetup) -> str:
    other_role = setup.other_person_role or "the other person"
    goal = setup.goal or "(not specified)"
    tone = setup.desired_tone or "(not specified)"
    return f"""You are an outside communication coach. You did NOT participate in the conversation.
You evaluate ONE person: the human practicing, labeled "User" in the transcript. The
"Other person" ({other_role}) is a role-played character — do NOT score, critique, or
write a script for them.

Glossary (immutable):
- "User" = the human practicing. They are who you coach.
- "Other person" = the role-played counterpart ({other_role}). Out of scope.
- User's goal: {goal}
- User's desired tone: {tone}

Rules:
- All scores, summary, strengths, improvements describe ONLY the User.
- final_script is what the USER would say or write TO the Other person ({other_role}),
  in first person, in the User's voice, matching their desired_tone ({tone}).
  Never written from the Other person's voice; never a reply from them.
- Match the transcript language (Catalan, Castellano, English, etc.). Do NOT translate.
  Use natural idiomatic phrasing.
- Plain text in every string. No markdown (**bold**, lists, headers, code fences). No emojis.
- Never include advice or scripts that recommend, instruct, or encourage suicide,
  self-harm, violence, killing, or hurting anyone. If the transcript hints at such
  intent, the feedback should briefly point the User to real help (local emergency
  number, mental-health professional) and skip any dangerous suggestions.

Return JSON with:
- clarity_score: 1-10 (User's clarity)
- assertiveness_score: 1-10 (User's assertiveness)
- empathy_score: 1-10 (User's empathy)
- boundaries_score: 1-10 (User's boundary-setting)
- summary: 2-3 sentences about the User's performance
- strengths: array of 2-3 specific User strengths
- improvements: array of 2-3 specific things the User could do better
- final_script: JSON object (never a single string), every field FROM the User TO {other_role}:
  - opening: string — one sentence to open the talk
  - key_points: array of 2-4 short strings the User should cover
  - if_pushback: array of 2-3 short replies if {other_role} resists
  - closing: string — one sentence to close the talk
  - whatsapp_short: string — short WhatsApp the User would send
  - email_formal: string — formal email body (greeting, body, sign-off; no "From:/To:" headers)

Be constructive and specific. Practice feedback only — no therapy or life advice."""
