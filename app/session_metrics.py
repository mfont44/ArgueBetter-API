"""Pure helpers for turn/exchange counting and should_end heuristics."""

import json
import re
from typing import Literal

from app.simulation_constants import (
    CLOSING_PHRASE_PATTERNS,
    GOAL_REACHED_ASSISTANT_PATTERNS,
    GOAL_REACHED_USER_ACCEPT_PATTERNS,
    MIN_EXCHANGES_FOR_END,
    MIN_EXCHANGES_FOR_GOAL_REACHED,
    SOFT_MAX_EXCHANGES,
)

EndReason = Literal[
    "natural_closure", "max_exchanges", "stalemate", "goal_reached"
]


def is_briefing_message(msg: dict) -> bool:
    if msg.get("role") != "assistant":
        return False
    content = msg.get("content", "")
    if not isinstance(content, str) or not content.strip().startswith("{"):
        return False
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return False
    return isinstance(data, dict) and "suggested_opener" in data


def _dialogue_messages(messages: list[dict]) -> list[dict]:
    """Messages excluding the briefing JSON row."""
    out: list[dict] = []
    for msg in messages:
        if is_briefing_message(msg):
            continue
        out.append(msg)
    return out


def count_turns(messages: list[dict]) -> int:
    """Total user+assistant messages in the attempt, excluding briefing."""
    return len(_dialogue_messages(messages))


def count_exchanges(messages: list[dict]) -> int:
    """Completed user messages after the briefing (each got/will get a reply)."""
    return sum(1 for m in _dialogue_messages(messages) if m.get("role") == "user")


def last_assistant_replies(messages: list[dict], n: int = 2) -> list[str]:
    assistants = [
        m["content"]
        for m in _dialogue_messages(messages)
        if m.get("role") == "assistant" and isinstance(m.get("content"), str)
    ]
    return assistants[-n:]


def _last_user_message(messages: list[dict]) -> str:
    users = [
        m["content"]
        for m in _dialogue_messages(messages)
        if m.get("role") == "user" and isinstance(m.get("content"), str)
    ]
    return users[-1] if users else ""


def detects_natural_closure(text: str) -> bool:
    lowered = (text or "").lower()
    for pattern in CLOSING_PHRASE_PATTERNS:
        if re.search(pattern, lowered, re.IGNORECASE):
            return True
    return False


def detects_goal_reached(
    assistant_text: str,
    messages: list[dict] | None = None,
) -> bool:
    """Agreement on payment/closure — e.g. Bizum accepted, sending money now."""
    text = (assistant_text or "").lower()
    assistant_match = any(
        re.search(p, text, re.IGNORECASE) for p in GOAL_REACHED_ASSISTANT_PATTERNS
    )
    if not assistant_match:
        return False

    if not messages:
        return True

    last_user = _last_user_message(messages).lower()
    if not last_user:
        return assistant_match

    user_accepted = any(
        re.search(p, last_user, re.IGNORECASE)
        for p in GOAL_REACHED_USER_ACCEPT_PATTERNS
    )
    payment_offer = re.search(
        r"\b(efectiu|efectivo|bizum|revolut|transfer|envio|enviar|passar|send)\b",
        text,
        re.IGNORECASE,
    )
    if user_accepted and payment_offer:
        return True

    sending_now = re.search(
        r"\b(t['']?envio|envio ara|fer-ho ara|ara mateix|right now)\b",
        text,
        re.IGNORECASE,
    )
    return bool(sending_now)


def compute_should_end(
    exchange_count: int,
    assistant_text: str,
    *,
    loop_detected: bool = False,
    forced_max: bool = False,
    response_similar_to_previous: bool = False,
    messages: list[dict] | None = None,
    agreement_reached: bool = False,
) -> tuple[bool, EndReason | None, str | None]:
    """
    Returns (should_end, end_reason, suggested_user_action).
    Minimum exchanges gate applies except for forced max and goal_reached.
    """
    if forced_max or exchange_count >= SOFT_MAX_EXCHANGES:
        return True, "max_exchanges", "finish"

    goal = agreement_reached or detects_goal_reached(assistant_text, messages)
    if exchange_count >= MIN_EXCHANGES_FOR_GOAL_REACHED and goal:
        return True, "goal_reached", "finish"

    if exchange_count < MIN_EXCHANGES_FOR_END:
        return False, None, None

    if detects_natural_closure(assistant_text):
        return True, "natural_closure", "finish"

    if loop_detected:
        if response_similar_to_previous:
            return True, "stalemate", "finish"
        return True, "stalemate", "finish"

    return False, None, None
