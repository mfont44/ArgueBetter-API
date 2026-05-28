"""Guardrails on simulation prompt size and per-difficulty differentiation.

Goal: keep the per-turn simulation system prompt lean so recurring inference cost stays
bounded. The hard limits below are deliberately generous; they only fire if the prompt
regresses to its pre-optimization size.
"""

from app.models import ConversationSetup
from app.prompts import (
    build_closing_system_content,
    build_simulation_system_content,
    create_artifacts_system_prompt,
    feedback_system_prompt,
)
from app.simulation_constants import DIFFICULTY_BEHAVIOR

# Pre-optimization simulation prompt clocked in around 4800-5200 chars; the
# compact build is ~2200. Safety + knowledge-boundary blocks added ~400 chars;
# 3400 leaves headroom for typical character sheets without permitting a
# regression to the old verbose layout.
SIMULATION_PROMPT_CHAR_BUDGET = 3400


def _setup() -> ConversationSetup:
    return ConversationSetup(
        category="family_friends",
        title="Gas money",
        situation_context="My friend owes me 20€ for gas and keeps avoiding paying.",
        goal="Get repaid the 20€",
        fear=None,
        desired_tone="calm",
        other_person_role="Friend",
        other_person_profile="Avoids conflict",
        personality_tags=["Defensive"],
        difficulty=3,
    )


def _sheet() -> dict:
    return {
        "display_name": "Friend",
        "role": "Friend",
        "traits": ["Defensive"],
        "profile_summary": "Avoids conflict",
        "motivation_one_liner": "Keep the friendship",
        "speech_style": "evasive",
        "likely_objections": ["I forgot", "Can we do installments?"],
        "red_lines": ["public shaming"],
        "de_escalation_triggers": ["calm tone"],
        "forbidden_inventions": ["kids", "divorce"],
        "user_goal_one_liner": "Get repaid for gas",
        "other_person_obligations": ["Owes the user for gas costs"],
        "who_owes_whom": "Other person owes user money for gas",
        "key_facts": [
            "Friend owes user money for gas",
            "Exact amount not yet stated in conversation.",
        ],
    }


def test_simulation_prompt_under_char_budget():
    content = build_simulation_system_content(_setup(), 3, _sheet())
    assert len(content) < SIMULATION_PROMPT_CHAR_BUDGET, (
        f"simulation prompt grew to {len(content)} chars; "
        f"budget is {SIMULATION_PROMPT_CHAR_BUDGET}"
    )


def test_profile_json_is_compact_no_indent():
    """PROFILE JSON must be single-line (no 2-space indent newlines)."""
    content = build_simulation_system_content(_setup(), 3, _sheet())
    profile_section = content.split("## PROFILE\n", 1)[1].split("\n\n", 1)[0]
    # Compact JSON has no newline-then-indent inside it.
    assert "\n  " not in profile_section
    # And it should start with { and end with } on the same line.
    assert profile_section.startswith("{") and profile_section.rstrip().endswith("}")


def test_simulation_prompt_differs_per_difficulty():
    setup = _setup()
    sheet = _sheet()
    p1 = build_simulation_system_content(setup, 1, sheet)
    p5 = build_simulation_system_content(setup, 5, sheet)
    assert p1 != p5, "difficulty 1 vs 5 must produce different prompts"
    assert "Difficulty level 1/5" in p1
    assert "Difficulty level 5/5" in p5
    # DIFFICULTY_BEHAVIOR head substring survives.
    assert DIFFICULTY_BEHAVIOR[1].split(":", 1)[0] in p1
    assert DIFFICULTY_BEHAVIOR[5].split(":", 1)[0] in p5


def test_key_facts_block_precedes_behavior_section():
    content = build_simulation_system_content(_setup(), 3, _sheet())
    assert content.index("KEY_FACTS") < content.index("## BEHAVIOR")
    assert content.index("## BEHAVIOR") < content.lower().index("anti-loop")


def test_case_frame_is_omitted_from_simulator():
    """Privacy: the briefing summary/objective leaks the user's plan into the
    role-played other person's prompt, so simulation builders must ignore it."""
    content = build_simulation_system_content(
        _setup(),
        3,
        _sheet(),
        conversation_summary=(
            "Summary: The user wants to understand a tense social situation.\n"
            "User objective: Get a direct answer without generic advice."
        ),
    )
    assert "## CASE FRAME" not in content
    assert "tense social situation" not in content
    assert "direct answer without generic advice" not in content
    assert "User objective" not in content


def test_long_setup_is_truncated_in_scenario():
    long_text = (
        "Aquesta es una situacio molt llarga que descriu pas a pas tot el que ha "
        "passat amb el meu amic durant mesos: viatges, gasolina, conversacions, "
        "promeses incomplertes, i molts detalls que no calen per simular la "
        "conversa amb ell. Realment no cal repetir tot aixo cada torn al model."
    ) * 4
    setup = ConversationSetup(
        category="family_friends",
        title="Long",
        situation_context=long_text,
        goal=long_text,
        fear=None,
        desired_tone="calm",
        other_person_role="Friend",
        other_person_profile="Avoids conflict",
        personality_tags=["Defensive"],
        difficulty=3,
    )
    content = build_simulation_system_content(setup, 3, _sheet())
    scenario = content.split("Scenario: ", 1)[1].split("\nCategory:", 1)[0]
    assert len(scenario) <= 260, (
        f"Scenario block must be truncated; got {len(scenario)} chars"
    )


def test_closing_prompt_under_char_budget_and_includes_close_marker():
    content = build_closing_system_content(_setup(), 3, _sheet())
    assert len(content) < SIMULATION_PROMPT_CHAR_BUDGET
    assert "close" in content.lower() or "end now" in content.lower()


def test_create_artifacts_prompt_smaller_than_before():
    """create-artifacts is one-shot but still worth keeping lean."""
    prompt = create_artifacts_system_prompt(_setup())
    assert len(prompt) < 3200, f"create_artifacts prompt grew to {len(prompt)} chars"


def test_feedback_prompt_smaller_than_before():
    prompt = feedback_system_prompt(_setup())
    assert len(prompt) < 2800, f"feedback prompt grew to {len(prompt)} chars"
