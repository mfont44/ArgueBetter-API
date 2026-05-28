import json
from typing import Any

from groq import Groq

from app.config import settings


class JsonCompletionError(Exception):
    """LLM returned text that could not be parsed as JSON after retries."""

client = Groq(api_key=settings.groq_api_key)

# Groq hard limit per request (prompt + completion). Keep a margin for counting error.
_CONTEXT_RESERVE = 256
_PER_MESSAGE_OVERHEAD = 4
_DEFAULT_MAX_MESSAGE_CHARS = 1200


def estimate_tokens(text: str) -> int:
    """Rough token count (~4 chars/token). Good enough for budgeting."""
    return max(1, (len(text or "") + 3) // 4)


def _message_tokens(msg: dict[str, str]) -> int:
    return _PER_MESSAGE_OVERHEAD + estimate_tokens(msg.get("content", ""))


def _truncate_content(content: str, max_chars: int) -> str:
    if len(content) <= max_chars:
        return content
    return content[: max_chars - 14].rstrip() + "… [truncated]"


def _split_leading_system(messages: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Separate all leading system messages from dialogue."""
    system: list[dict[str, str]] = []
    rest = list(messages)
    while rest and rest[0]["role"] == "system":
        system.append(rest.pop(0))
    return system, rest


def fit_messages(
    messages: list[dict[str, str]],
    *,
    max_completion_tokens: int,
    max_message_chars: int = _DEFAULT_MAX_MESSAGE_CHARS,
) -> list[dict[str, str]]:
    """Trim history and message length so prompt tokens stay under the Groq limit."""
    max_input_tokens = (
        settings.groq_context_limit - _CONTEXT_RESERVE - max_completion_tokens
    )
    if max_input_tokens < 512:
        max_input_tokens = 512

    # System messages carry layered instructions (identity, KEY_FACTS, behavior +
    # difficulty, output style). They are built deliberately and must not be
    # truncated by the per-message char cap or trailing rules (difficulty,
    # output style, language matching) silently disappear, making difficulty 1
    # and 5 indistinguishable in production. Only enforce the cap on dialogue
    # messages; the second pass below trims further if total context still
    # overflows, falling back to system messages only as a last resort.
    normalized = [
        {
            "role": m["role"],
            "content": (
                m.get("content", "")
                if m["role"] == "system"
                else _truncate_content(m.get("content", ""), max_message_chars)
            ),
        }
        for m in messages
    ]

    system, rest = _split_leading_system(normalized)

    def total_tokens(msgs: list[dict[str, str]]) -> int:
        return sum(_message_tokens(m) for m in msgs)

    # Drop oldest dialogue only — never drop system blocks first
    while rest and total_tokens(system + rest) > max_input_tokens:
        rest.pop(0)

    fitted = system + rest
    while fitted and total_tokens(fitted) > max_input_tokens:
        # Prefer trimming longest non-system message
        candidates = [
            i for i, m in enumerate(fitted) if m["role"] != "system"
        ]
        if not candidates:
            candidates = list(range(len(fitted)))
        idx = max(candidates, key=lambda i: len(fitted[i]["content"]))
        content = fitted[idx]["content"]
        if len(content) <= 200:
            break
        fitted[idx]["content"] = _truncate_content(
            content, max(200, len(content) // 2)
        )

    return fitted


def _create_chat_completion(
    messages: list[dict[str, str]],
    *,
    temperature: float,
    max_tokens: int,
    response_format: dict[str, str] | None = None,
):
    max_tokens = min(max_tokens, settings.groq_max_completion_tokens)
    fitted = fit_messages(messages, max_completion_tokens=max_tokens)
    kwargs: dict[str, Any] = {
        "model": settings.groq_model,
        "messages": fitted,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if response_format is not None:
        kwargs["response_format"] = response_format
    return client.chat.completions.create(**kwargs)


def chat_completion(
    messages: list[dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 512,
) -> str:
    response = _create_chat_completion(
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return response.choices[0].message.content or ""


def chat_completion_simulation_turn(
    messages: list[dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 512,
) -> dict[str, Any]:
    """Single simulation turn: in-character reply plus agreement_reached flag."""
    response = _create_chat_completion(
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content or ""
    try:
        data = json.loads(_strip_json_fences(raw))
    except json.JSONDecodeError:
        return {"reply": raw, "agreement_reached": False}
    if not isinstance(data, dict):
        return {"reply": raw, "agreement_reached": False}
    return data


def _strip_json_fences(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return raw


def chat_completion_json(
    messages: list[dict[str, str]],
    temperature: float = 0.5,
    max_tokens: int = 1536,
    *,
    max_retries: int = 2,
) -> dict[str, Any]:
    max_tokens = min(max_tokens, settings.groq_max_completion_tokens)
    messages = [
        *messages,
        {
            "role": "user",
            "content": "Respond with valid JSON only, no markdown fences.",
        },
    ]

    last_exc: json.JSONDecodeError | None = None
    last_raw = ""
    attempt_max_tokens = max_tokens

    for attempt in range(max_retries + 1):
        attempt_temp = (
            temperature
            if attempt == 0
            else max(0.2, temperature - 0.15 * attempt)
        )
        response = _create_chat_completion(
            messages,
            temperature=attempt_temp,
            max_tokens=attempt_max_tokens,
            response_format={"type": "json_object"},
        )
        choice = response.choices[0]
        last_raw = choice.message.content or ""
        try:
            return json.loads(_strip_json_fences(last_raw))
        except json.JSONDecodeError as exc:
            last_exc = exc
            if choice.finish_reason == "length":
                attempt_max_tokens = min(
                    settings.groq_max_completion_tokens,
                    attempt_max_tokens + 512,
                )

    raise JsonCompletionError(
        f"Could not parse LLM JSON after {max_retries + 1} attempts"
    ) from last_exc


def format_dialogue_for_llm(
    messages: list[dict[str, str]],
    *,
    max_completion_tokens: int = 1536,
    max_lines: int = 40,
) -> str:
    """Build a transcript string that fits within the context budget."""
    lines: list[str] = []
    for m in messages[-max_lines:]:
        role = "User" if m["role"] == "user" else "Other person"
        content = m.get("content", "")
        if m["role"] == "assistant" and content.startswith("{"):
            continue
        lines.append(f"{role}: {_truncate_content(content, 800)}")

    header_budget = settings.groq_context_limit - _CONTEXT_RESERVE - max_completion_tokens
    max_dialogue_tokens = max(512, header_budget - 1500)
    max_chars = max_dialogue_tokens * 4

    dialogue = "\n".join(lines)
    if len(dialogue) <= max_chars:
        return dialogue

    trimmed_lines: list[str] = []
    used = 0
    for line in reversed(lines):
        line_len = len(line) + 1
        if used + line_len > max_chars:
            break
        trimmed_lines.insert(0, line)
        used += line_len

    if len(trimmed_lines) < len(lines):
        omitted = len(lines) - len(trimmed_lines)
        trimmed_lines.insert(0, f"[Earlier {omitted} messages omitted for length]")

    return "\n".join(trimmed_lines)
