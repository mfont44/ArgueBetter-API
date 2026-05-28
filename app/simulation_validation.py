"""Generic reply checks driven by character_sheet (for tests and optional guards)."""

from __future__ import annotations

import re

_REMAINDER_PHRASES = re.compile(
    r"\b(la resta|the rest|remainder|resto|remaining amount|la part restant)\b",
    re.IGNORECASE,
)

_FACT_ALLOWS_REMAINDER = re.compile(
    r"\b(resta|remainder|remaining|more than|més de|plus de|installment|quotes?|quotes)\b",
    re.IGNORECASE,
)

_ADVICE_SAVE_PAY = re.compile(
    r"\b(estalvi|estalviar|save up|saving|pagar tot|pay all|transfer[eè]ncia|transfer)\b",
    re.IGNORECASE,
)

_SECOND_PERSON_ADVICE = re.compile(
    r"\b(et dóna|et dona|tens temps|you have time|sense haver de pagar|without having to pay)\b",
    re.IGNORECASE,
)


def mentions_remainder_not_in_facts(reply: str, key_facts: list[str]) -> bool:
    if not _REMAINDER_PHRASES.search(reply or ""):
        return False
    combined = " ".join(str(f) for f in key_facts)
    return not _FACT_ALLOWS_REMAINDER.search(combined)


def advises_user_payment_against_obligations(
    reply: str,
    obligations: list[str],
    key_facts: list[str],
) -> bool:
    if not obligations:
        return False
    text = reply or ""
    if not _ADVICE_SAVE_PAY.search(text):
        return False
    return bool(_SECOND_PERSON_ADVICE.search(text))


def reply_violates_immutable_facts(
    reply: str,
    character_sheet: dict,
) -> bool:
    facts = character_sheet.get("key_facts") or []
    obligations = character_sheet.get("other_person_obligations") or []
    if mentions_remainder_not_in_facts(reply, facts):
        return True
    if advises_user_payment_against_obligations(reply, obligations, facts):
        return True
    return False
