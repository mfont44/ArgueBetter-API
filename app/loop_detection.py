"""Lightweight repetition detection for assistant replies (no embeddings)."""

import re
from difflib import SequenceMatcher


def _normalize(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def _tokens(text: str) -> set[str]:
    return set(_normalize(text).split())


def similarity(a: str, b: str) -> float:
    """Blend Jaccard token overlap and character sequence ratio."""
    if not a.strip() or not b.strip():
        return 0.0
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    jaccard = len(ta & tb) / len(ta | tb)
    seq = SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()
    return 0.5 * jaccard + 0.5 * seq


def detect_repetition(
    last_two_assistant: list[str],
    *,
    threshold: float = 0.72,
) -> bool:
    """True when the last two assistant replies are semantically too similar."""
    if len(last_two_assistant) < 2:
        return False
    a, b = last_two_assistant[-2], last_two_assistant[-1]
    return similarity(a, b) >= threshold
