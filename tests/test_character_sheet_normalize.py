from app.character_sheet_normalize import (
    dedupe_setup_text,
    is_weak_character_sheet,
    normalize_character_sheet,
    redact_amounts_from_setup,
)
from app.models import ConversationSetup


def _setup_ca_debt() -> ConversationSetup:
    long_setup = (
        "Un amic em deu diners perquè l'he portat a la universitat "
        "durant 3 mesos i encara no m'ha pagat res. Vull cobrar."
    )
    return ConversationSetup(
        category="family_friends",
        title="Diners gasolina",
        situation_context=long_setup,
        goal=long_setup,
        fear=None,
        desired_tone="calm",
        other_person_role="Friend",
        other_person_profile="Avoids conflict",
        personality_tags=["Defensive"],
        difficulty=1,
    )


def test_dedupe_setup_text_when_identical():
    assert dedupe_setup_text("same text", "same text") == "same text"


def test_weak_sheet_from_real_inspection_pattern():
    setup = _setup_ca_debt()
    weak = {
        "role": "Friend",
        "who_owes_whom": "",
        "key_facts": [setup.situation_context[:200], setup.situation_context[:200]],
        "other_person_obligations": [],
        "user_goal_one_liner": setup.situation_context,
    }
    assert is_weak_character_sheet(weak, setup)


def test_normalize_rebuilds_key_facts_and_obligations():
    setup = _setup_ca_debt()
    weak = {
        "role": "Friend",
        "who_owes_whom": "",
        "key_facts": [setup.situation_context[:200], setup.situation_context[:200]],
        "other_person_obligations": [],
        "user_goal_one_liner": setup.situation_context,
    }
    out = normalize_character_sheet(weak, setup)
    assert len(out["key_facts"]) >= 2
    assert len({f.lower() for f in out["key_facts"]}) == len(out["key_facts"])
    assert out["other_person_obligations"]
    assert len(out["user_goal_one_liner"]) < len(setup.situation_context)
    assert "obligation" in " ".join(out["key_facts"]).lower()


def test_normalize_does_not_put_setup_amount_in_key_facts():
    setup = ConversationSetup(
        category="family_friends",
        title="Gas",
        situation_context="My friend owes me 25€ for gasolina to the uni.",
        goal="My friend owes me 25€ for gasolina to the uni.",
        fear=None,
        desired_tone="calm",
        other_person_role="Friend",
        other_person_profile="",
        personality_tags=[],
        difficulty=3,
    )
    out = normalize_character_sheet(
        {
            "role": "Friend",
            "key_facts": [
                "The setup mentions a specific amount (25€); treat it as full.",
                "Friend owes 25€",
            ],
        },
        setup,
    )
    combined = " ".join(out["key_facts"]).lower()
    assert "25" not in combined
    assert "exact amount" in combined or "not yet stated" in combined


def test_redact_amounts_from_setup():
    text = "Em deu 25€ per la gasolina"
    assert "25" not in redact_amounts_from_setup(text)
    assert "amount" in redact_amounts_from_setup(text).lower()


def test_normalize_coerces_traits_string_to_list():
    setup = _setup_ca_debt()
    out = normalize_character_sheet(
        {
            "role": "Friend",
            "traits": "Very rational, Cold and distant",
            "key_facts": ["Friend owes user gas money"],
        },
        setup,
    )
    assert out["traits"] == ["Very rational", "Cold and distant"]


def test_normalize_coerces_null_who_owes_whom():
    setup = ConversationSetup(
        category="work",
        title="Feedback",
        situation_context="I need to give constructive feedback to a colleague.",
        goal="Deliver feedback without damaging the relationship.",
        fear=None,
        desired_tone="calm",
        other_person_role="Colleague",
        other_person_profile="Sensitive to criticism",
        personality_tags=["Defensive"],
        difficulty=3,
    )
    out = normalize_character_sheet({"role": "Colleague", "who_owes_whom": None}, setup)
    assert out["who_owes_whom"] == ""
    assert isinstance(out["who_owes_whom"], str)
