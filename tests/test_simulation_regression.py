import json
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.fact_corrections import is_likely_factual_correction
from app.models import ConversationSetup
from app.prompts import build_simulation_system_content
from app.simulation_validation import reply_violates_immutable_facts

GAS_SHEET = {
    "display_name": "Friend",
    "role": "Friend",
    "traits": ["Defensive"],
    "profile_summary": "Avoids conflict",
    "user_goal_one_liner": "Get repaid for gas",
    "who_owes_whom": "Other person owes user money for gas",
    "other_person_obligations": ["Owes the user for gas costs"],
    "key_facts": [
        "Friend owes user money for gas",
        "Exact amount not yet stated in the conversation.",
    ],
    "likely_objections": ["Can we do installments?"],
}

CREATE_BODY = {
    "category": "family_friends",
    "title": "Gas money",
    "situation_context": "My friend owes me 20€ for gas and keeps avoiding paying.",
    "goal": "Get repaid the 20€",
    "desired_tone": "calm",
    "other_person_role": "Friend",
    "other_person_profile": "Avoids conflict",
    "personality_tags": ["Defensive"],
    "difficulty": 1,
}


def _setup() -> ConversationSetup:
    return ConversationSetup(**CREATE_BODY, fear=None)


def test_merged_prompt_facts_before_negotiation():
    content = build_simulation_system_content(_setup(), 1, GAS_SHEET)
    kf = content.index("KEY_FACTS")
    behavior = content.index("## BEHAVIOR")
    anti = content.lower().index("anti-loop")
    assert kf < behavior < anti
    assert "immutable" in content.lower()
    assert "until the user" in content.lower()


def test_simulation_prompt_redacts_setup_amount():
    setup = ConversationSetup(
        category="family_friends",
        title="Gas",
        situation_context="Friend owes me 25€ for gasolina.",
        goal="Friend owes me 25€ for gasolina.",
        fear=None,
        desired_tone="calm",
        other_person_role="Friend",
        other_person_profile="",
        personality_tags=[],
        difficulty=3,
    )
    content = build_simulation_system_content(setup, 3, GAS_SHEET)
    assert "25€" not in content
    assert "25" not in content.split("KEY_FACTS")[1].split("## BEHAVIOR")[0]


def test_correction_heuristic():
    assert is_likely_factual_correction("Pero si nomes son 20€")


def _sim_turn(reply: str, *, agreement_reached: bool = False) -> dict:
    return {"reply": reply, "agreement_reached": agreement_reached}


@patch("app.routers.conversations.chat_completion_simulation_turn")
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations.db_get", new_callable=AsyncMock)
@patch("app.routers.conversations.db_patch", new_callable=AsyncMock)
def test_gas_money_message_flow_prompt_and_corrections(
    mock_patch,
    mock_db_get,
    mock_db_post,
    mock_chat,
    client,
    auth_headers,
):
    conv_id = str(uuid4())
    conv_row = {
        "id": conv_id,
        "user_id": "user-123",
        "status": "active",
        "difficulty": 1,
        "character_sheet": GAS_SHEET,
        **CREATE_BODY,
        "fear": None,
    }
    briefing = {"suggested_opener": "Hi", "summary": "Friend owes 20€", "objective": "Get paid"}
    history_after_user2 = [
        {"role": "assistant", "content": json.dumps(briefing)},
        {"role": "user", "content": "Recordes els 20€ de gasolina?"},
        {
            "role": "assistant",
            "content": "Podríem repartir el pagament en dues o tres quotes?",
        },
        {
            "role": "user",
            "content": "Ho estalvies i m'ho dones tot de cop quan ho tinguis?",
        },
    ]

    good_reply = (
        "Entenc. No faré quotes: quan pugui et pago els 20€ sencers. "
        "Em va bé en uns dies."
    )

    mock_chat.return_value = _sim_turn(good_reply)
    mock_db_get.side_effect = [
        [conv_row],
        history_after_user2,
    ]
    mock_db_post.side_effect = [
        [{"id": str(uuid4())}],
        [{"id": str(uuid4())}],
    ]

    resp = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "Ho estalvies i m'ho dones tot de cop quan ho tinguis?"},
        headers=auth_headers,
    )
    assert resp.status_code == 200

    llm_messages = mock_chat.call_args[0][0]
    system_content = next(m["content"] for m in llm_messages if m["role"] == "system")
    assert "KEY_FACTS" in system_content
    assert system_content.index("KEY_FACTS") < system_content.lower().index("anti-loop")
    assert not reply_violates_immutable_facts(good_reply, GAS_SHEET)

    bad = (
        "20 € ara i la resta quan tinguis efectiu. Això et dóna temps per estalviar."
    )
    assert reply_violates_immutable_facts(bad, GAS_SHEET)


@patch("app.routers.conversations.chat_completion_simulation_turn")
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations.db_get", new_callable=AsyncMock)
@patch("app.routers.conversations.db_patch", new_callable=AsyncMock)
def test_correction_persisted_in_key_facts(
    mock_patch,
    mock_db_get,
    mock_db_post,
    mock_chat,
    client,
    auth_headers,
):
    conv_id = str(uuid4())
    conv_row = {
        "id": conv_id,
        "user_id": "user-123",
        "status": "active",
        "difficulty": 1,
        "character_sheet": dict(GAS_SHEET),
        **CREATE_BODY,
        "fear": None,
    }
    history = [
        {"role": "assistant", "content": json.dumps({"suggested_opener": "Hi"})},
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "quotes ok"},
    ]

    mock_chat.return_value = _sim_turn("Entenc, són només 20 €. Et pago ara.")
    mock_db_get.side_effect = [
        [conv_row],
        [*history, {"role": "user", "content": "Pero si nomes son 20€"}],
    ]
    mock_db_post.side_effect = [
        [{"id": str(uuid4())}],
        [{"id": str(uuid4())}],
    ]

    resp = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "Pero si nomes son 20€"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    mock_patch.assert_called_once()
    patched = mock_patch.call_args[0][1]["character_sheet"]
    assert any("User correction" in f for f in patched["key_facts"])
