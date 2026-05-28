"""Detect user factual corrections and merge into character_sheet.key_facts."""

from __future__ import annotations

import re

_CORRECTION_PATTERNS = [
    r"\b(però|but|however|només|nomes|only|just|actually|en realitat)\b",
    r"\b(no són|no son|not \d+|aren't|isn't only)\b",
    r"\b(em deus|tu em deus|you owe me|me debes|jo no et dec)\b",
    r"\b(és només|es solo|it's only|són només|son solo)\b",
    r"\b(incorrecte|wrong|that's wrong|no és així)\b",
]

_CORRECTION_RE = re.compile("|".join(_CORRECTION_PATTERNS), re.IGNORECASE)


def is_likely_factual_correction(text: str) -> bool:
    """Generic heuristics for user correcting scenario facts (not debt-specific)."""
    t = (text or "").strip()
    if len(t) < 4:
        return False
    if len(t) > 400:
        return False
    return bool(_CORRECTION_RE.search(t))


def correction_to_fact_line(text: str) -> str:
    line = " ".join((text or "").split())
    return f"User correction (confirmed): {line}"


def _fact_exists(facts: list[str], line: str) -> bool:
    key = line.lower().strip()
    for f in facts:
        if f.lower().strip() == key:
            return True
        if key in f.lower():
            return True
    return False


def merge_correction_into_sheet(sheet: dict, user_message: str) -> dict:
    """Append confirmed correction to key_facts if new."""
    if not is_likely_factual_correction(user_message):
        return sheet
    line = correction_to_fact_line(user_message)
    facts = list(sheet.get("key_facts") or [])
    if not isinstance(facts, list):
        facts = []
    facts = [str(f) for f in facts]
    if _fact_exists(facts, line):
        return sheet
    return {**sheet, "key_facts": [*facts, line]}
