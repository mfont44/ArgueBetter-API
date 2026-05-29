import pytest
from pydantic import ValidationError

from app.language import output_language_instruction
from app.models import NewConversationRequest


def test_output_language_instruction_catalan():
    text = output_language_instruction("ca")
    assert "Output language: Catalan" in text
    assert "Do NOT translate" in text


def test_output_language_instruction_unknown_falls_back_to_english():
    text = output_language_instruction("fr")
    assert "Output language: English" in text


def test_new_conversation_request_language_default_en():
    body = NewConversationRequest(
        category="work_career",
        title="T",
        situation_context="S",
        goal="G",
        desired_tone="calm",
        other_person_role="Manager",
        other_person_profile="Strict",
    )
    assert body.language == "en"


def test_new_conversation_request_rejects_invalid_language():
    with pytest.raises(ValidationError):
        NewConversationRequest(
            category="work_career",
            title="T",
            situation_context="S",
            goal="G",
            desired_tone="calm",
            other_person_role="Manager",
            other_person_profile="Strict",
            language="fr",
        )


def test_conversation_insert_persists_language():
    from app.models import ConversationSetup
    from app.routers.conversations import _conversation_insert

    setup = ConversationSetup(
        category="work_career",
        title="T",
        situation_context="S",
        goal="G",
        fear=None,
        desired_tone="calm",
        other_person_role="Manager",
        other_person_profile="Strict",
        personality_tags=[],
        difficulty=3,
        language="ca",
    )
    row = _conversation_insert(
        "user-1",
        setup,
        practice_session_id="session-1",
        attempt_number=1,
        character_sheet={},
    )
    assert row["language"] == "ca"
