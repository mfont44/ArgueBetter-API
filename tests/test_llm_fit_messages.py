from unittest.mock import patch

from app.llm import fit_messages
from app.models import ConversationSetup
from app.prompts import build_simulation_system_content
from app.simulation_constants import DIFFICULTY_BEHAVIOR


def test_fit_messages_preserves_system_when_trimming_dialogue():
    system_content = (
        "KEY_FACTS (immutable - do not invert roles, debts, or obligations):\n"
        "- Friend owes user 20 EUR\n"
        "## BEHAVIOR\npartial concession"
    )
    messages = [{"role": "system", "content": system_content}]
    for i in range(40):
        messages.append({"role": "user", "content": f"User message {i} " * 120})
        messages.append({"role": "assistant", "content": f"Assistant reply {i} " * 120})

    with patch("app.llm.settings") as mock_settings:
        mock_settings.groq_context_limit = 4096
        fitted = fit_messages(
            messages,
            max_completion_tokens=512,
            max_message_chars=300,
        )

    system_msgs = [m for m in fitted if m["role"] == "system"]
    assert len(system_msgs) >= 1
    combined = " ".join(m["content"] for m in system_msgs)
    assert "KEY_FACTS" in combined

    assert len(fitted) < len(messages)
    assert all(m["role"] == "system" for m in fitted[: len(system_msgs)])


def test_fit_messages_does_not_truncate_system_per_message_cap():
    """Regression: per-message char cap must NOT shorten system blocks, otherwise
    trailing rules (BEHAVIOR/difficulty, OUTPUT STYLE) silently disappear and
    difficulty 1 vs 5 produce identical prompts.
    """
    long_system = "KEY_FACTS\n" + ("- fact line that should survive\n" * 200)
    assert len(long_system) > 1200

    fitted = fit_messages(
        [
            {"role": "system", "content": long_system},
            {"role": "user", "content": "hi"},
        ],
        max_completion_tokens=512,
        max_message_chars=1200,
    )

    sys_msg = next(m for m in fitted if m["role"] == "system")
    assert sys_msg["content"] == long_system
    assert "[truncated]" not in sys_msg["content"]


def _setup() -> ConversationSetup:
    return ConversationSetup(
        category="family_friends",
        title="Gas money",
        situation_context="Friend owes me 20 EUR for gas and avoids paying.",
        goal="Get repaid 20 EUR",
        fear=None,
        desired_tone="calm",
        other_person_role="Friend",
        other_person_profile="Avoids conflict",
        personality_tags=["Warm"],
        difficulty=3,
    )


def _sheet() -> dict:
    return {
        "display_name": "Friend",
        "role": "Friend",
        "traits": ["Warm"],
        "profile_summary": "Avoids conflict",
        "motivation_one_liner": "Keep the friendship",
        "speech_style": "warm",
        "likely_objections": ["I forgot"],
        "red_lines": ["public shaming"],
        "de_escalation_triggers": ["calm tone"],
        "forbidden_inventions": ["kids"],
        "user_goal_one_liner": "User wants 20 EUR back",
        "other_person_obligations": ["Owes user gas money"],
        "who_owes_whom": "Other person owes user",
        "key_facts": ["Friend owes user gas money"],
    }


def test_difficulty_text_survives_fit_messages():
    """The difficulty-specific behavior block must reach the model after fit_messages,
    otherwise difficulty 1 and difficulty 5 are indistinguishable in production.
    """
    setup = _setup()
    sheet = _sheet()
    fitted_systems: dict[int, str] = {}
    for diff in (1, 5):
        sys_content = build_simulation_system_content(setup, diff, sheet)
        fitted = fit_messages(
            [
                {"role": "system", "content": sys_content},
                {"role": "user", "content": "User (practicing): hi"},
            ],
            max_completion_tokens=512,
        )
        fitted_systems[diff] = fitted[0]["content"]

    assert (
        f"Difficulty level 1/5" in fitted_systems[1]
    ), "difficulty 1 marker must survive fit_messages"
    assert (
        f"Difficulty level 5/5" in fitted_systems[5]
    ), "difficulty 5 marker must survive fit_messages"
    assert (
        DIFFICULTY_BEHAVIOR[1].split(":", 1)[0] in fitted_systems[1]
    ), "DIFFICULTY_BEHAVIOR[1] head must survive fit_messages"
    assert (
        DIFFICULTY_BEHAVIOR[5].split(":", 1)[0] in fitted_systems[5]
    ), "DIFFICULTY_BEHAVIOR[5] head must survive fit_messages"
    assert fitted_systems[1] != fitted_systems[5], (
        "fitted system prompts for difficulty 1 and 5 must differ"
    )
