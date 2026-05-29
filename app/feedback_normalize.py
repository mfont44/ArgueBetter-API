"""Normalize LLM feedback final_script into the shape the API and frontend expect."""

from __future__ import annotations

import json
import re
from typing import Any

from app.language import output_language_instruction

FINAL_SCRIPT_KEYS = (
    "opening",
    "key_points",
    "if_pushback",
    "closing",
    "whatsapp_short",
    "email_formal",
)

# camelCase aliases the model sometimes returns
_FIELD_ALIASES: dict[str, str] = {
    "keyPoints": "key_points",
    "ifPushback": "if_pushback",
    "whatsappShort": "whatsapp_short",
    "emailFormal": "email_formal",
}


def _string_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if item is not None and str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _str_field(data: dict[str, Any], key: str) -> str:
    raw = data.get(key)
    if raw is None:
        return ""
    return str(raw).strip()


def _split_sentences(text: str) -> list[str]:
    """Split prose into sentences; keeps Catalan/Spanish punctuation."""
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _script_from_plain_text(text: str) -> dict[str, Any]:
    """When the model returns one paragraph instead of a structured object."""
    text = text.strip()
    if not text:
        return {key: ([] if key in ("key_points", "if_pushback") else "") for key in FINAL_SCRIPT_KEYS}

    sentences = _split_sentences(text)
    if len(sentences) <= 1:
        return {
            "opening": text,
            "key_points": [],
            "if_pushback": [],
            "closing": "",
            "whatsapp_short": text[:280] if len(text) > 280 else text,
            "email_formal": text,
        }

    opening = sentences[0]
    closing = sentences[-1] if len(sentences) > 1 else ""
    middle = sentences[1:-1] if len(sentences) > 2 else []

    return {
        "opening": opening,
        "key_points": middle,
        "if_pushback": [],
        "closing": closing if closing != opening else "",
        "whatsapp_short": text[:280] if len(text) > 280 else text,
        "email_formal": text,
    }


def _coerce_raw_dict(value: object) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return {}
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
        return _script_from_plain_text(stripped)
    return {}


def _apply_aliases(data: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for key, val in data.items():
        target = _FIELD_ALIASES.get(key, key)
        if target in merged and merged[target]:
            continue
        merged[target] = val
    return merged


def final_script_has_content(script: dict[str, Any]) -> bool:
    if _str_field(script, "opening"):
        return True
    if _string_list(script.get("key_points")):
        return True
    if _str_field(script, "closing"):
        return True
    if _str_field(script, "whatsapp_short"):
        return True
    if _str_field(script, "email_formal"):
        return True
    return False


def normalize_final_script(value: object) -> dict[str, Any]:
    """
    Return a final_script dict with all expected keys.
    Accepts structured objects, camelCase keys, JSON strings, or legacy plain-text scripts.
    """
    raw = _apply_aliases(_coerce_raw_dict(value))
    if raw and not any(k in raw for k in FINAL_SCRIPT_KEYS):
        # Dict with unexpected shape only — treat as empty
        if len(raw) == 1 and isinstance(next(iter(raw.values())), str):
            raw = _script_from_plain_text(str(next(iter(raw.values()))))
        elif all(isinstance(v, str) for v in raw.values()):
            raw = _script_from_plain_text(" ".join(str(v) for v in raw.values() if v))

    return {
        "opening": _str_field(raw, "opening"),
        "key_points": _string_list(raw.get("key_points")),
        "if_pushback": _string_list(raw.get("if_pushback")),
        "closing": _str_field(raw, "closing"),
        "whatsapp_short": _str_field(raw, "whatsapp_short"),
        "email_formal": _str_field(raw, "email_formal"),
    }


def final_script_retry_instruction(language: str = "en") -> str:
    return (
        "Your previous response had an invalid final_script. "
        "final_script MUST be a JSON object (not a string) with exactly these keys: "
        "opening (string), key_points (array of strings), if_pushback (array of strings), "
        "closing (string), whatsapp_short (string), email_formal (string). "
        "Every key must be present. key_points and if_pushback must be arrays, not strings. "
        f"{output_language_instruction(language)}"
    )
