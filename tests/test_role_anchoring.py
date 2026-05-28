from app.models import ConversationSetup
from app.prompts import (
    build_simulation_system_content,
    create_artifacts_system_prompt,
    immutable_facts_rules,
    key_facts_system_block,
    role_anchoring_rules,
)
from app.routers.conversations import _history_to_llm_messages, _simulation_system_blocks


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
        difficulty=1,
    )


def _sheet() -> dict:
    return {
        "role": "Friend",
        "user_goal_one_liner": "User wants to be repaid 20€ for gas",
        "who_owes_whom": "Other person owes user 20€",
        "other_person_obligations": ["Owes the user 20€ for gas"],
        "key_facts": ["Friend owes user 20€"],
    }


def test_create_prompt_requests_key_facts_fields():
    prompt = create_artifacts_system_prompt(_setup())
    assert "who_owes_whom" in prompt
    assert "key_facts" in prompt
    assert "user_goal_one_liner" in prompt
    assert "MUST NOT be a copy-paste" in prompt
    assert "other_person_obligations" in prompt


def test_merged_simulation_prompt_includes_role_anchoring_and_order():
    content = build_simulation_system_content(_setup(), 1, _sheet())
    assert "Role anchoring" in content
    assert "Friend" in content
    assert "never speak as the user" in content.lower()
    assert content.index("KEY_FACTS") < content.lower().index("anti-loop")
    assert "immutable" in content.lower()


def test_immutable_facts_rules_present():
    assert "do not invent" in immutable_facts_rules().lower()


def test_key_facts_block_rendered():
    block = key_facts_system_block(_sheet())
    assert block is not None
    assert "KEY_FACTS" in block
    assert "owes user 20€" in block.lower()


def test_history_labels():
    setup = _setup()
    blocks = _simulation_system_blocks(setup, 1, _sheet())
    assert len(blocks) == 1
    messages = _history_to_llm_messages(
        [
            {"role": "user", "content": "You owe me 20 euros."},
            {"role": "assistant", "content": "I know, I will sort it out."},
        ],
        blocks,
    )
    user_msg = next(m for m in messages if m["role"] == "user")
    asst_msg = next(m for m in messages if m["role"] == "assistant")
    assert user_msg["content"].startswith("User (practicing):")
    # Assistant content is passed unprefixed: chat role already identifies the speaker,
    # and any "You (as Friend):" prefix would only encourage the model to echo it back.
    assert "You (as" not in asst_msg["content"]
    assert asst_msg["content"] == "I know, I will sort it out."


def test_role_anchoring_rules_debt_prohibition():
    rules = role_anchoring_rules("Friend")
    assert "pay you money that you owe them" in rules


def test_single_system_block_per_turn():
    blocks = _simulation_system_blocks(_setup(), 1, _sheet())
    assert len(blocks) == 1
    assert "KEY_FACTS" in blocks[0]


def test_difficulty_3_mentions_resistance():
    from app.simulation_constants import DIFFICULTY_BEHAVIOR

    assert "resistance" in DIFFICULTY_BEHAVIOR[3].lower()
