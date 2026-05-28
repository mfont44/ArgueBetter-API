import json
from unittest.mock import AsyncMock, patch
from uuid import uuid4

SAMPLE_ARTIFACTS = {
    "briefing": {
        "summary": "Summary",
        "objective": "Objective",
        "risks": ["r1"],
        "key_points": ["k1"],
        "suggested_opener": "Hi",
    },
    "character_sheet": {
        "display_name": "Manager",
        "role": "Manager",
        "traits": ["Cold"],
        "profile_summary": "Strict manager",
        "motivation_one_liner": "Protect the team",
        "speech_style": "terse",
        "likely_objections": ["no budget"],
        "red_lines": ["public blame"],
        "de_escalation_triggers": ["clear data"],
        "forbidden_inventions": ["kids", "divorce"],
        "user_goal_one_liner": "Get clarity on timeline",
        "who_owes_whom": "Neither owes money",
        "key_facts": [
            "User is asking for a raise timeline",
            "Manager controls budget decisions",
        ],
        "other_person_obligations": [],
    },
}

CREATE_BODY = {
    "category": "work_career",
    "title": "Raise",
    "situation_context": "Ask for a raise",
    "goal": "Get clarity on timeline",
    "desired_tone": "calm",
    "other_person_role": "Manager",
    "other_person_profile": "Strict",
    "personality_tags": ["Cold"],
}


def _messages_history(exchanges: int) -> list[dict]:
    rows = [
        {
            "role": "assistant",
            "content": json.dumps({**SAMPLE_ARTIFACTS["briefing"]}),
        }
    ]
    for i in range(exchanges):
        rows.append({"role": "user", "content": f"user {i}"})
        rows.append({"role": "assistant", "content": f"assistant {i}"})
    return rows


@patch("app.routers.conversations.rpc_restore_credit", new_callable=AsyncMock)
@patch("app.routers.conversations.rpc_consume_credit", new_callable=AsyncMock)
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations.chat_completion_json")
@patch("app.routers.conversations._generate_create_artifacts")
def test_create_returns_character_sheet(
    mock_artifacts,
    mock_json,
    mock_db_post,
    mock_consume,
    mock_restore,
    client,
    auth_headers,
):
    from app.models import BriefingResponse, CharacterSheet

    mock_consume.return_value = 1
    mock_artifacts.return_value = (
        BriefingResponse(**SAMPLE_ARTIFACTS["briefing"]),
        SAMPLE_ARTIFACTS["briefing"],
        CharacterSheet(**SAMPLE_ARTIFACTS["character_sheet"]),
    )
    conv_id = str(uuid4())
    mock_db_post.side_effect = [
        [{"id": conv_id}],
        [{"id": str(uuid4())}],
    ]

    resp = client.post("/conversations", json=CREATE_BODY, headers=auth_headers)

    assert resp.status_code == 200
    data = resp.json()
    assert data["difficulty"] == 3
    assert data["character_sheet"]["role"] == "Manager"
    insert_payload = mock_db_post.call_args_list[0][0][1]
    assert insert_payload["difficulty"] == 3
    assert insert_payload["character_sheet"]["role"] == "Manager"
    assert insert_payload["conversation_summary"] == (
        "Summary: Summary\nUser objective: Objective"
    )


@patch("app.routers.conversations.rpc_restore_credit", new_callable=AsyncMock)
@patch("app.routers.conversations.rpc_consume_credit", new_callable=AsyncMock)
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations._max_attempt_number", new_callable=AsyncMock)
@patch("app.routers.conversations._load_owned_conversation", new_callable=AsyncMock)
@patch("app.routers.conversations._generate_create_artifacts")
def test_retry_copies_difficulty(
    mock_artifacts,
    mock_load,
    mock_max_attempt,
    mock_db_post,
    mock_consume,
    mock_restore,
    client,
    auth_headers,
):
    from app.models import BriefingResponse, CharacterSheet

    source_id = uuid4()
    mock_load.return_value = {
        "id": str(source_id),
        "status": "completed",
        "practice_session_id": str(uuid4()),
        "difficulty": 5,
        **{k: CREATE_BODY[k] for k in CREATE_BODY if k != "personality_tags"},
        "personality_tags": CREATE_BODY["personality_tags"],
        "fear": None,
    }
    mock_max_attempt.return_value = 1
    mock_consume.return_value = 0
    mock_artifacts.return_value = (
        BriefingResponse(**SAMPLE_ARTIFACTS["briefing"]),
        SAMPLE_ARTIFACTS["briefing"],
        CharacterSheet(**SAMPLE_ARTIFACTS["character_sheet"]),
    )
    conv_id = str(uuid4())
    mock_db_post.side_effect = [
        [{"id": conv_id}],
        [{"id": str(uuid4())}],
    ]

    resp = client.post(
        "/conversations",
        json={"retry_of_conversation_id": str(source_id)},
        headers=auth_headers,
    )

    assert resp.status_code == 200
    insert_payload = mock_db_post.call_args_list[0][0][1]
    assert insert_payload["difficulty"] == 5


def _sim_turn(reply: str, *, agreement_reached: bool = False) -> dict:
    return {"reply": reply, "agreement_reached": agreement_reached}


@patch("app.routers.conversations.MAX_HISTORY", 100)
@patch("app.routers.conversations.chat_completion_simulation_turn")
@patch("app.routers.conversations.db_patch", new_callable=AsyncMock)
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations.db_get", new_callable=AsyncMock)
def test_send_message_should_end_at_max_exchanges(
    mock_db_get,
    mock_db_post,
    mock_db_patch,
    mock_chat,
    client,
    auth_headers,
):
    conv_id = str(uuid4())
    history_before = _messages_history(11)
    history_after_post = [
        *history_before,
        {"role": "user", "content": "twelfth user message"},
    ]

    mock_db_get.side_effect = [
        [
            {
                "id": conv_id,
                "user_id": "user-123",
                "status": "active",
                "difficulty": 3,
                "character_sheet": SAMPLE_ARTIFACTS["character_sheet"],
                **CREATE_BODY,
                "fear": None,
            }
        ],
        history_after_post,
    ]
    mock_db_post.side_effect = [
        [{"id": str(uuid4())}],
        [{"id": str(uuid4())}],
    ]
    mock_chat.return_value = _sim_turn("Let's pick this up tomorrow.")

    resp = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "twelfth user message"},
        headers=auth_headers,
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["exchange_count"] == 12
    assert data["should_end"] is True
    assert data["end_reason"] == "max_exchanges"
    assert data["suggested_user_action"] == "finish"
    system_contents = " ".join(
        m.get("content", "")
        for m in mock_chat.call_args[0][0]
        if m.get("role") == "system"
    ).lower()
    assert "close" in system_contents or "end now" in system_contents


@patch("app.routers.conversations.chat_completion_simulation_turn")
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations.db_get", new_callable=AsyncMock)
def test_send_message_goal_reached_on_agreement_reached(
    mock_db_get,
    mock_db_post,
    mock_chat,
    client,
    auth_headers,
):
    conv_id = str(uuid4())
    labels_reply = (
        "D'acord, procedirem a retornar totes les etiquetes, el teixit i qualsevol "
        "altre material. La recollida es farà dins de 48 hores i l'enviament "
        "immediatament després."
    )
    history = [
        {"role": "assistant", "content": json.dumps(SAMPLE_ARTIFACTS["briefing"])},
        {"role": "user", "content": "Necessito que retorneu el material"},
        {"role": "assistant", "content": "Ho haurem de mirar."},
        {"role": "user", "content": "Cal una data concreta"},
        {"role": "assistant", "content": "Potser la setmana vinent."},
    ]
    mock_db_get.side_effect = [
        [
            {
                "id": conv_id,
                "user_id": "user-123",
                "status": "active",
                "difficulty": 3,
                "character_sheet": SAMPLE_ARTIFACTS["character_sheet"],
                **CREATE_BODY,
                "fear": None,
            }
        ],
        [*history, {"role": "user", "content": "D'acord, feu la recollida aquesta setmana"}],
    ]
    mock_db_post.side_effect = [
        [{"id": str(uuid4())}],
        [{"id": str(uuid4())}],
    ]
    mock_chat.return_value = _sim_turn(labels_reply, agreement_reached=True)

    resp = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "D'acord, feu la recollida aquesta setmana"},
        headers=auth_headers,
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["assistant_message"] == labels_reply
    assert data["exchange_count"] == 3
    assert data["should_end"] is True
    assert data["end_reason"] == "goal_reached"
    assert data["suggested_user_action"] == "finish"


def test_loop_detected_in_prompt():
    from app.models import ConversationSetup
    from app.prompts import loop_detected_block
    from app.routers.conversations import _history_to_llm_messages, _simulation_system_blocks

    duplicate = "No, I will not approve that under any circumstances."
    history = [
        {
            "role": "assistant",
            "content": json.dumps(SAMPLE_ARTIFACTS["briefing"]),
        },
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": duplicate},
        {"role": "user", "content": "u2"},
    ]
    setup = ConversationSetup(**CREATE_BODY, fear=None, difficulty=3)
    sheet = {
        **SAMPLE_ARTIFACTS["character_sheet"],
        "key_facts": ["Manager controls budget"],
        "who_owes_whom": "Neither owes money",
    }
    blocks = _simulation_system_blocks(
        setup, 3, sheet, loop_block=loop_detected_block()
    )
    llm_messages = _history_to_llm_messages(history, blocks)
    assert loop_detected_block() in llm_messages[0]["content"]


@patch("app.routers.conversations.chat_completion_simulation_turn")
@patch("app.routers.conversations.db_patch", new_callable=AsyncMock)
@patch("app.routers.conversations.db_post", new_callable=AsyncMock)
@patch("app.routers.conversations.db_get", new_callable=AsyncMock)
def test_send_message_prompt_omits_conversation_summary(
    mock_db_get,
    mock_db_post,
    mock_db_patch,
    mock_chat,
    client,
    auth_headers,
):
    """Privacy: the conversation summary leaks the user's plan, so the simulator
    must never receive it (briefing case frame and explicit user objective)."""
    conv_id = str(uuid4())
    mock_db_get.side_effect = [
        [
            {
                "id": conv_id,
                "user_id": "user-123",
                "status": "active",
                "difficulty": 3,
                "character_sheet": SAMPLE_ARTIFACTS["character_sheet"],
                "conversation_summary": "Summary: The user wants to understand why the manager's friend felt uneasy around them.\nUser objective: Get an honest answer without turning this into advice-giving.",
                **CREATE_BODY,
                "fear": None,
            }
        ],
        [
            {"role": "assistant", "content": json.dumps(SAMPLE_ARTIFACTS["briefing"])},
            {"role": "user", "content": "Why did your friend react like that?"},
        ],
    ]
    mock_db_post.side_effect = [
        [{"id": str(uuid4())}],
        [{"id": str(uuid4())}],
    ]
    mock_chat.return_value = _sim_turn(
        "I can only tell you what I noticed from my side."
    )

    resp = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "Why did your friend react like that?"},
        headers=auth_headers,
    )

    assert resp.status_code == 200
    system_content = next(
        m["content"] for m in mock_chat.call_args[0][0] if m["role"] == "system"
    )
    assert "## CASE FRAME" not in system_content
    assert "The user wants to understand why the manager's friend felt uneasy around them." not in system_content
    assert "Get an honest answer without turning this into advice-giving." not in system_content
    assert "User objective" not in system_content
