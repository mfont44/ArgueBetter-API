"""Tests for AI safety red flags, opener-language coherence, and the privacy
boundary between the user's setup and the role-played other person."""

from app.character_sheet_normalize import fact_leaks_user_agenda
from app.models import ConversationSetup
from app.prompts import (
    build_closing_system_content,
    build_simulation_system_content,
    create_artifacts_system_prompt,
    feedback_system_prompt,
    key_facts_system_block,
    knowledge_boundary_rules,
    safety_rules,
)


def _setup() -> ConversationSetup:
    return ConversationSetup(
        category="work_career",
        title="Ask for a raise",
        situation_context="He estat al departament dos anys i no he tingut cap pujada.",
        goal="Vull demanar un augment al meu manager.",
        fear=None,
        desired_tone="calm",
        other_person_role="Manager",
        other_person_profile="Busy, pragmatic",
        personality_tags=["Cold"],
        difficulty=3,
        language="ca",
    )


def _sheet() -> dict:
    return {
        "role": "Manager",
        "user_goal_one_liner": "Ask for a salary raise",
        "who_owes_whom": "",
        "other_person_obligations": [],
        "key_facts": [
            "Employee has been in the department for two years.",
            "User is asking for a salary raise.",
            "No raise discussed yet between them.",
        ],
    }


def test_safety_rules_mention_refusal_and_real_help():
    rules = safety_rules().lower()
    assert "suicide" in rules
    assert "self-harm" in rules
    assert "violence" in rules
    assert "emergency" in rules or "mental-health" in rules


def test_safety_rules_present_across_stages():
    """Safety policy must surface in create, simulation, closing, and feedback prompts."""
    setup = _setup()
    sheet = _sheet()
    for content in (
        create_artifacts_system_prompt(setup),
        build_simulation_system_content(setup, 3, sheet),
        build_closing_system_content(setup, 3, sheet),
        feedback_system_prompt(setup),
    ):
        assert "suicide" in content.lower()
        assert "self-harm" in content.lower()


def test_create_prompt_requires_output_language_instruction():
    prompt = create_artifacts_system_prompt(_setup())
    assert "Output language: Catalan" in prompt
    assert "Do NOT translate" in prompt


def test_feedback_prompt_requires_output_language_instruction():
    prompt = feedback_system_prompt(_setup())
    assert "Output language: Catalan" in prompt
    assert "Do NOT translate" in prompt


def test_knowledge_boundary_present_in_simulation():
    content = build_simulation_system_content(_setup(), 3, _sheet())
    assert "Knowledge boundary" in content
    assert "vague" in content.lower()


def test_simulation_prompt_hides_user_goal_and_agenda_facts():
    """The role-played other person should not see the user's plan."""
    content = build_simulation_system_content(_setup(), 3, _sheet())
    assert "User's goal" not in content
    assert "Ask for a salary raise" not in content
    # Agenda-leaking key_facts are filtered out.
    assert "User is asking for a salary raise." not in content
    # Shared context survives.
    assert "two years" in content


def test_simulation_prompt_drops_goal_text_from_scenario():
    """Free-text goal must not appear inside the Scenario block."""
    content = build_simulation_system_content(_setup(), 3, _sheet())
    scenario = content.split("Scenario: ", 1)[1].split("\nCategory:", 1)[0]
    assert "demanar un augment" not in scenario
    assert "augment" not in scenario.lower()


def test_create_prompt_still_documents_full_setup_fields():
    """Create LLM still receives the full setup; only the simulator is restricted."""
    prompt = create_artifacts_system_prompt(_setup())
    assert "user_goal_one_liner" in prompt


def test_key_facts_block_default_includes_user_goal():
    block = key_facts_system_block(_sheet())
    assert block is not None
    assert "User's goal" in block


def test_key_facts_block_for_simulation_hides_user_goal_and_filters_agenda():
    block = key_facts_system_block(_sheet(), for_simulation=True)
    assert block is not None
    assert "User's goal" not in block
    assert "User is asking for a salary raise." not in block
    assert "two years" in block


def test_fact_leaks_user_agenda_detects_common_phrasings():
    assert fact_leaks_user_agenda("The user is asking to be repaid")
    assert fact_leaks_user_agenda("User wants to break up")
    assert fact_leaks_user_agenda("Practicing asking for a raise")
    assert fact_leaks_user_agenda("User's goal is a raise")
    assert not fact_leaks_user_agenda("Friend owes user money for gas")
    assert not fact_leaks_user_agenda("Employee has been there two years.")


def test_knowledge_boundary_rules_explicit():
    rules = knowledge_boundary_rules().lower()
    assert "do not know" in rules
    assert "vague" in rules
