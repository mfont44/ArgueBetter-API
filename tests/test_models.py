import pytest
from pydantic import ValidationError

from app.models import NewConversationRequest


def test_difficulty_default_3():
    body = NewConversationRequest(
        category="work_career",
        title="T",
        situation_context="S",
        goal="G",
        desired_tone="calm",
        other_person_role="Manager",
        other_person_profile="Strict",
    )
    assert body.difficulty == 3


def test_difficulty_out_of_range():
    with pytest.raises(ValidationError):
        NewConversationRequest(
            category="work_career",
            title="T",
            situation_context="S",
            goal="G",
            desired_tone="calm",
            other_person_role="Manager",
            other_person_profile="Strict",
            difficulty=6,
        )
