"""Normalize character_sheet after LLM create or when facts are weak."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import ConversationSetup

_MAX_GOAL_LINER = 140
_MAX_FACT_LEN = 280


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split())


def dedupe_setup_text(situation: str, goal: str) -> str:
    """Single setup source when frontend sends identical situation and goal."""
    situation = (situation or "").strip()
    goal = (goal or "").strip()
    if not situation:
        return goal
    if not goal or _norm(situation) == _norm(goal):
        return situation
    return f"{situation}\n{goal}"


def _coerce_str_list(value: object) -> list[str]:
    """Accept list or comma/semicolon-separated string from LLM output."""
    if value is None:
        return []
    if isinstance(value, list):
        return _dedupe_facts([str(item).strip() for item in value if str(item).strip()])
    text = str(value).strip()
    if not text:
        return []
    parts = re.split(r"[,;]\s*|\n", text)
    return _dedupe_facts([part.strip() for part in parts if part.strip()])


def _coerce_list_fields(sheet: dict, fields: tuple[str, ...]) -> None:
    for field in fields:
        sheet[field] = _coerce_str_list(sheet.get(field))


def _dedupe_facts(facts: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in facts:
        fact = (raw or "").strip()
        if not fact:
            continue
        key = _norm(fact)
        if key in seen:
            continue
        seen.add(key)
        out.append(fact)
    return out


def _fact_is_setup_copy(fact: str, setup_text: str) -> bool:
    nf = _norm(fact)
    ns = _norm(setup_text)
    if not nf or not ns:
        return False
    if nf == ns:
        return True
    if len(nf) >= 40 and nf in ns:
        return True
    if len(nf) >= 80 and ns.startswith(nf[: min(len(nf), 180)]):
        return True
    return False


def _facts_are_weak(facts: list[str], setup_text: str) -> bool:
    useful = [f for f in facts if f.strip() and not _fact_is_setup_copy(f, setup_text)]
    if len(useful) < 2:
        return True
    if len(facts) >= 2 and len(useful) <= len(facts) // 2:
        return True
    return False


def _truncate_at_word(text: str, max_len: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0]
    return (cut or text[:max_len]).rstrip() + "…"


def _summarize_user_goal(goal: str, setup_text: str) -> str:
    for source in (goal, setup_text):
        source = (source or "").strip()
        if not source:
            continue
        first = re.split(r"[.!?\n]", source, maxsplit=1)[0].strip()
        if first:
            return _truncate_at_word(first, _MAX_GOAL_LINER)
    return "Achieve what the user described in the practice setup."


def _extract_key_facts_from_setup(setup_text: str, other_person_role: str) -> list[str]:
    """Heuristic bullets from setup text — generic obligation/direction."""
    text = setup_text.strip()
    if not text:
        return []

    facts: list[str] = []
    role = other_person_role or "the other person"
    lower = text.lower()

    transport = re.search(
        r"(portat|portado|driven|transportat|a la uni|universitat|university)",
        lower,
    )
    months = re.search(
        r"(\d+)\s*(mesos|months|setmanes|weeks)",
        lower,
    )
    if transport:
        if months:
            facts.append(
                f"The user has been helping or transporting the {role} "
                f"for about {months.group(1)} {months.group(2)} (from the setup)."
            )
        else:
            facts.append(
                f"The user has been helping or transporting the {role} (from the setup)."
            )

    if re.search(
        r"(no ha pagat|not paid|hasn.t paid|encara no|still hasn.t|avoiding paying|sense pagar)",
        lower,
    ):
        facts.append(f"The {role} has not yet fulfilled the payment or promise in the setup.")

    if re.search(
        r"(em deu|em deveu|deu diners|owes me|owe me|owes the user|debe|me debe|"
        r"ha de pagar|has to pay me|should pay me|repaid|cobrar|get repaid)",
        lower,
    ):
        facts.append(
            f"In this scenario the {role} (you in role-play) has an obligation "
            f"toward the user — money, a promise, or repayment described in the setup."
        )
        facts.append("The user is asking to be paid, repaid, or for that obligation to be met.")

    if re.search(
        r"(€|eur|euro|dollar|\$|£|diners|deute|debt|gasolina|gas|cost|payment|pagament|cobrar|repaid)",
        lower,
    ):
        facts.append(
            "There is money or shared cost owed (e.g. gas); the exact amount is not "
            "stated in the conversation yet — wait for the user to say it."
        )

    if re.search(r"(demano|demana|asking|raised|portar el tema|talk about)", lower):
        facts.append("The user raised this issue; they are practicing asking for resolution.")

    if not facts:
        sentences = [s.strip() for s in re.split(r"[.!?]\s+", text) if len(s.strip()) > 20]
        for sent in sentences[:3]:
            facts.append(_truncate_at_word(sent, _MAX_FACT_LEN))

    return _dedupe_facts(facts)[:5]


_AMOUNT_IN_FACT = re.compile(
    r"\d+\s*(€|eur|euros?|dollars?|\$|£)|mentions a specific amount",
    re.IGNORECASE,
)

# Phrases that describe the USER's plan/intent rather than shared context.
# Used to hide agenda-leaking key_facts from the role-played other person.
_USER_AGENDA_IN_FACT = re.compile(
    r"\b("
    r"user is (asking|requesting|going to|planning|practicing)|"
    r"user wants|user'?s goal|user'?s objective|user raised|"
    r"the user plans|the user intends|practicing asking|"
    r"user is the one"
    r")\b",
    re.IGNORECASE,
)


def _strip_amount_from_facts(facts: list[str]) -> list[str]:
    """Remove bullets that leak setup amounts into KEY_FACTS."""
    return [f for f in facts if not _AMOUNT_IN_FACT.search(f)]


def fact_leaks_user_agenda(fact: str) -> bool:
    """True when a key_facts bullet describes the user's private intent.

    The role-played other person must not see "the user is asking for X" before
    the user actually says it in chat; shared facts (debt direction, obligations,
    timeline) stay visible.
    """
    return bool(_USER_AGENDA_IN_FACT.search(fact or ""))


def redact_amounts_from_setup(text: str) -> str:
    """Redact currency amounts for the other-person simulation prompt."""
    return re.sub(
        r"\d+\s*(€|eur|euros?|dollars?|\$|£)",
        "[amount — only use after the user states it in chat]",
        text,
        flags=re.IGNORECASE,
    )


def _infer_obligations(setup_text: str, other_person_role: str) -> list[str]:
    lower = setup_text.lower()
    role = other_person_role or "the other person"
    obligations: list[str] = []

    if re.search(
        r"(em deu|owes|owe me|debe|ha de pagar|should pay|repay|cobrar|repaid|promesa|promise)",
        lower,
    ):
        obligations.append(
            f"As the {role}, you owe or promised the user what the setup describes — "
            f"do not ask them to pay you for that same obligation."
        )

    if re.search(r"(no ha pagat|not paid|encara no|avoiding)", lower):
        obligations.append(
            "You have not yet done what the setup says you should (payment, favor return, etc.)."
        )

    return _dedupe_facts(obligations)


def is_weak_character_sheet(sheet: dict, setup: "ConversationSetup") -> bool:
    setup_text = dedupe_setup_text(setup.situation_context, setup.goal)
    facts = sheet.get("key_facts") or []
    if not isinstance(facts, list):
        return True
    goal = (sheet.get("user_goal_one_liner") or "").strip()
    if _norm(goal) == _norm(setup_text) and len(goal) > 80:
        return True
    return _facts_are_weak([str(f) for f in facts], setup_text)


def normalize_character_sheet(sheet_raw: dict, setup: "ConversationSetup") -> dict:
    """Fill defaults, dedupe facts, rebuild weak key_facts from setup."""
    sheet = dict(sheet_raw)
    setup_text = dedupe_setup_text(setup.situation_context, setup.goal)
    role = setup.other_person_role or "Other person"

    if not sheet.get("role"):
        sheet["role"] = role
    _coerce_list_fields(
        sheet,
        (
            "traits",
            "likely_objections",
            "red_lines",
            "de_escalation_triggers",
            "forbidden_inventions",
        ),
    )
    if not sheet.get("traits"):
        sheet["traits"] = list(setup.personality_tags)
    if not sheet.get("profile_summary"):
        sheet["profile_summary"] = setup.other_person_profile
    if not sheet.get("display_name"):
        sheet["display_name"] = role

    goal_liner = (sheet.get("user_goal_one_liner") or "").strip()
    if not goal_liner or _norm(goal_liner) == _norm(setup_text):
        sheet["user_goal_one_liner"] = _summarize_user_goal(setup.goal, setup_text)

    raw_facts = sheet.get("key_facts") or []
    facts = _coerce_str_list(raw_facts)
    facts = [f for f in facts if not _fact_is_setup_copy(f, setup_text)]
    facts = _strip_amount_from_facts(facts)

    if _facts_are_weak(facts, setup_text):
        extracted = _extract_key_facts_from_setup(setup_text, role)
        for bullet in extracted:
            if bullet not in facts:
                facts.append(bullet)
        facts = _dedupe_facts(facts)[:5]

    facts = _strip_amount_from_facts(facts)
    sheet["key_facts"] = facts

    obligations = _coerce_str_list(sheet.get("other_person_obligations"))
    if not obligations:
        obligations = _infer_obligations(setup_text, role)
    sheet["other_person_obligations"] = obligations[:4]

    who = (sheet.get("who_owes_whom") or "").strip()
    if not who and facts:
        lower_setup = setup_text.lower()
        if re.search(r"(em deu|owes me|owe me|debe)", lower_setup):
            who = f"The {role} has an obligation toward the user (see KEY_FACTS)."
    sheet["who_owes_whom"] = who

    return sheet
