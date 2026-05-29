import json
import re
import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError

from app.auth import get_current_user_id
from app.config import settings
from app.db import (
    db_delete,
    db_get,
    db_patch,
    db_post,
    rpc_consume_credit,
    rpc_restore_credit,
)
from app.character_sheet_normalize import (
    is_weak_character_sheet,
    normalize_character_sheet,
)
from app.feedback_normalize import (
    final_script_has_content,
    final_script_retry_instruction,
    normalize_final_script,
)
from app.fact_corrections import merge_correction_into_sheet
from app.llm import (
    JsonCompletionError,
    chat_completion_json,
    chat_completion_simulation_turn,
    format_dialogue_for_llm,
)
from app.loop_detection import detect_repetition, similarity
from app.models import (
    BriefingResponse,
    CharacterSheet,
    ConversationSetup,
    CreateConversationResponse,
    FinishConversationResponse,
    NewConversationRequest,
    RetryConversationRequest,
    SendMessageRequest,
    SendMessageResponse,
)
from app.prompts import (
    build_closing_system_content,
    build_simulation_system_content,
    create_artifacts_system_prompt,
    create_artifacts_user_prompt,
    feedback_system_prompt,
    loop_detected_block,
    stronger_close_instruction,
)
from app.session_metrics import (
    compute_should_end,
    count_exchanges,
    count_turns,
    is_briefing_message,
    last_assistant_replies,
)
from app.simulation_constants import MAX_HISTORY, SOFT_MAX_EXCHANGES

router = APIRouter(prefix="/conversations", tags=["conversations"])

_RETRY_BODY_KEYS = (
    "retry_of_conversation_id",
    "retryOfConversationId",
    "source_conversation_id",
    "sourceConversationId",
)

# Matches a leaked speaker-label prefix like "You (as Friend):", "Other person:", or
# "Assistant:" at the very start of a line. Repeated application strips stacked prefixes.
_LEAKED_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"you\s*\(as[^)]*\)"
    r"|other\s*person"
    r"|assistant"
    r"|user\s*\(practicing\)"
    r")\s*:\s*",
    re.IGNORECASE,
)

# Markdown bold/italic markers wrapping inline text. Non-greedy so we don't span paragraphs.
_MD_BOLD_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", re.DOTALL)
_MD_ITALIC_RE = re.compile(r"(?<![\*_\w])([\*_])(?=\S)([^\*_\n]+?)(?<=\S)\1(?![\*_\w])")
_MD_HEADER_RE = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_MD_CODE_FENCE_RE = re.compile(r"^\s*```[^\n]*\n?|\n?```\s*$", re.MULTILINE)

# Unicode pictographic / emoji ranges. Covers BMP symbols, supplementary planes,
# regional indicators, dingbats, and the variation/zero-width selectors that follow them.
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\u2300-\u23FF"
    "\u2B00-\u2BFF"
    "\uFE0F"
    "\u200D"
    "]",
    flags=re.UNICODE,
)


def _strip_leaked_prefixes(text: str, other_person_role: str) -> str:
    """Strip speaker-label prefixes the model may have echoed from history formatting."""
    role = (other_person_role or "").strip()
    role_re = (
        re.compile(rf"^\s*{re.escape(role)}\s*:\s*", re.IGNORECASE) if role else None
    )
    cleaned = text
    for _ in range(3):
        before = cleaned
        cleaned = _LEAKED_PREFIX_RE.sub("", cleaned, count=1)
        if role_re is not None:
            cleaned = role_re.sub("", cleaned, count=1)
        if cleaned == before:
            break
    return cleaned


def _strip_markdown(text: str) -> str:
    cleaned = _MD_CODE_FENCE_RE.sub("", text)
    cleaned = _MD_HEADER_RE.sub("", cleaned)
    cleaned = _MD_BOLD_RE.sub(r"\2", cleaned)
    cleaned = _MD_BOLD_RE.sub(r"\2", cleaned)
    cleaned = _MD_ITALIC_RE.sub(r"\2", cleaned)
    return cleaned


def _strip_emojis(text: str) -> str:
    return _EMOJI_RE.sub("", text)


def _sanitize_assistant_reply(text: str, other_person_role: str) -> str:
    """Defensive cleanup so leaked prefixes, Markdown, and emojis never reach the client."""
    if not text:
        return text
    cleaned = _strip_leaked_prefixes(text, other_person_role)
    cleaned = _strip_markdown(cleaned)
    cleaned = _strip_emojis(cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _simulation_turn(
    messages: list[dict[str, str]],
    *,
    other_person_role: str,
    temperature: float,
) -> tuple[str, bool]:
    turn = chat_completion_simulation_turn(
        messages,
        temperature=temperature,
        max_tokens=512,
    )
    reply = _sanitize_assistant_reply(
        str(turn.get("reply") or ""),
        other_person_role,
    )
    return reply, bool(turn.get("agreement_reached"))


def _score(value: object, default: int = 5) -> int:
    try:
        score = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        score = default
    return max(1, min(10, score))


def _string_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _feedback_payload(conversation_id: str, data: dict) -> dict:
    return {
        "conversation_id": conversation_id,
        "clarity_score": _score(data.get("clarity_score")),
        "assertiveness_score": _score(data.get("assertiveness_score")),
        "empathy_score": _score(data.get("empathy_score")),
        "boundaries_score": _score(data.get("boundaries_score")),
        "summary": str(data.get("summary") or ""),
        "strengths": _string_list(data.get("strengths")),
        "improvements": _string_list(data.get("improvements")),
        "final_script": normalize_final_script(data.get("final_script")),
    }


def _feedback_response(conversation_id: str, data: dict) -> FinishConversationResponse:
    payload = _feedback_payload(conversation_id, data)
    return FinishConversationResponse(**payload)


def _extract_retry_id(request: Request, raw: dict) -> object | None:
    for key in _RETRY_BODY_KEYS:
        retry_id = raw.get(key)
        if retry_id not in (None, ""):
            return retry_id

    referer = request.headers.get("referer", "")
    match = re.search(r"/practice/results/([0-9a-fA-F-]{36})(?:[/?#]|$)", referer)
    if match:
        return match.group(1)

    return None


def _conversation_summary_from_briefing(briefing: dict) -> str | None:
    summary = str(briefing.get("summary") or "").strip()
    objective = str(briefing.get("objective") or "").strip()
    lines: list[str] = []
    if summary:
        lines.append(f"Summary: {summary}")
    if objective:
        lines.append(f"User objective: {objective}")
    return "\n".join(lines) if lines else None


def _briefing_payload_from_history(history: list[dict]) -> dict | None:
    for msg in history:
        if not is_briefing_message(msg):
            continue
        content = msg.get("content", "")
        if not isinstance(content, str):
            continue
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _conversation_summary_for_prompt(conv: dict, history: list[dict]) -> str | None:
    summary = str(conv.get("conversation_summary") or "").strip()
    if summary:
        return summary
    briefing = _briefing_payload_from_history(history)
    if not briefing:
        return None
    return _conversation_summary_from_briefing(briefing)


def _setup_from_request(body: NewConversationRequest) -> ConversationSetup:
    return ConversationSetup(
        category=body.category,
        title=body.title,
        situation_context=body.situation_context,
        goal=body.goal,
        fear=body.fear,
        desired_tone=body.desired_tone,
        other_person_role=body.other_person_role,
        other_person_profile=body.other_person_profile,
        personality_tags=body.personality_tags,
        difficulty=body.difficulty,
        language=body.language,
    )


def _setup_from_row(row: dict) -> ConversationSetup:
    tags = row.get("personality_tags")
    if tags is None:
        tags = []
    return ConversationSetup(
        category=row["category"],
        title=row["title"],
        situation_context=row["situation_context"],
        goal=row["goal"],
        fear=row.get("fear"),
        desired_tone=row["desired_tone"],
        other_person_role=row["other_person_role"],
        other_person_profile=row["other_person_profile"],
        personality_tags=tags,
        difficulty=int(row.get("difficulty") or 3),
        language=row.get("language") or "en",
    )


def _character_sheet_from_dict(data: dict) -> CharacterSheet:
    if not data.get("display_name"):
        data = {**data, "display_name": data.get("role") or "Other person"}
    if not data.get("traits") and data.get("role"):
        pass
    if data.get("who_owes_whom") is None:
        data = {**data, "who_owes_whom": ""}
    return CharacterSheet.model_validate(data)


def _character_sheet_is_empty(sheet: object) -> bool:
    if sheet is None:
        return True
    if isinstance(sheet, dict):
        return len(sheet) == 0
    if isinstance(sheet, str):
        return sheet.strip() in ("", "{}")
    return False


def _parse_character_sheet(conv: dict) -> dict:
    raw = conv.get("character_sheet") or {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    return raw if isinstance(raw, dict) else {}


def _conversation_insert(
    user_id: str,
    setup: ConversationSetup,
    *,
    practice_session_id: str,
    attempt_number: int,
    character_sheet: dict,
    conversation_summary: str | None = None,
) -> dict:
    return {
        "user_id": user_id,
        "practice_session_id": practice_session_id,
        "attempt_number": attempt_number,
        "category": setup.category,
        "title": setup.title,
        "situation_context": setup.situation_context,
        "goal": setup.goal,
        "fear": setup.fear,
        "desired_tone": setup.desired_tone,
        "other_person_role": setup.other_person_role,
        "other_person_profile": setup.other_person_profile,
        "personality_tags": setup.personality_tags,
        "difficulty": setup.difficulty,
        "language": setup.language,
        "character_sheet": character_sheet,
        "conversation_summary": conversation_summary,
        "status": "active",
    }


async def _max_attempt_number(practice_session_id: str) -> int:
    rows = await db_get(
        "conversations",
        {
            "practice_session_id": f"eq.{practice_session_id}",
            "select": "attempt_number",
            "order": "attempt_number.desc",
            "limit": "1",
        },
    )
    if not rows:
        return 0
    return int(rows[0].get("attempt_number") or 0)


async def _load_owned_conversation(conversation_id: UUID, user_id: str) -> dict:
    rows = await db_get(
        "conversations",
        {
            "id": f"eq.{conversation_id}",
            "user_id": f"eq.{user_id}",
            "select": "*",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return rows[0]


def _generate_create_artifacts(
    setup: ConversationSetup,
) -> tuple[BriefingResponse, dict, CharacterSheet]:
    try:
        data = chat_completion_json(
            [
                {
                    "role": "system",
                    "content": create_artifacts_system_prompt(setup),
                },
                {"role": "user", "content": create_artifacts_user_prompt(setup)},
            ],
            max_tokens=settings.groq_max_completion_tokens,
        )
    except JsonCompletionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "briefing_generation_failed",
                "message": "Could not generate the practice briefing. Please try again.",
            },
        ) from exc

    briefing_raw = data.get("briefing") or data
    sheet_raw = data.get("character_sheet") or {}

    if "summary" in data and "briefing" not in data:
        briefing_raw = data

    sheet_raw = normalize_character_sheet(sheet_raw, setup)

    briefing = BriefingResponse(
        summary=briefing_raw.get("summary", ""),
        objective=briefing_raw.get("objective", ""),
        risks=briefing_raw.get("risks", []),
        key_points=briefing_raw.get("key_points", []),
        suggested_opener=briefing_raw.get("suggested_opener", ""),
    )
    sheet = _character_sheet_from_dict(sheet_raw)
    return briefing, briefing_raw, sheet


async def _ensure_character_sheet(conv: dict) -> dict:
    """Load sheet; backfill empty legacy rows; re-normalize weak sheets."""
    sheet = _parse_character_sheet(conv)
    setup = _setup_from_row(conv)

    if _character_sheet_is_empty(sheet):
        _, _, character_sheet = _generate_create_artifacts(setup)
        sheet_dict = character_sheet.model_dump()
    elif is_weak_character_sheet(sheet, setup):
        sheet_dict = normalize_character_sheet(sheet, setup)
    else:
        return sheet

    await db_patch(
        "conversations",
        {"character_sheet": sheet_dict},
        {"id": f"eq.{conv['id']}"},
    )
    conv["character_sheet"] = sheet_dict
    return sheet_dict


def _history_to_llm_messages(
    history: list[dict],
    system_blocks: list[str],
) -> list[dict[str, str]]:
    llm_messages: list[dict[str, str]] = []
    for block in system_blocks:
        llm_messages.append({"role": "system", "content": block})

    for msg in history:
        if msg.get("role") == "system":
            continue
        # The briefing JSON is for the user, not the simulator. KEY_FACTS, the
        # PROFILE block, and the Scenario line already give the model every
        # constraint, so re-injecting briefing prose each turn is dead weight.
        if is_briefing_message(msg):
            continue
        role = "assistant" if msg["role"] == "assistant" else "user"
        content = msg["content"]
        if role == "user":
            # Keep the "User (practicing):" tag — role_anchoring_rules references it
            # by name to prevent the model from speaking as the user.
            content = f"User (practicing): {content}"
        llm_messages.append({"role": role, "content": content})
    return llm_messages


def _simulation_system_blocks(
    setup: ConversationSetup,
    difficulty: int,
    character_sheet: dict,
    *,
    conversation_summary: str | None = None,
    loop_block: str | None = None,
    force_closing: bool = False,
) -> list[str]:
    if force_closing:
        content = build_closing_system_content(
            setup,
            difficulty,
            character_sheet,
            conversation_summary=conversation_summary,
        )
    else:
        content = build_simulation_system_content(
            setup,
            difficulty,
            character_sheet,
            conversation_summary=conversation_summary,
            loop_block=loop_block,
        )
    return [content]


async def _create_conversation_with_briefing(
    user_id: str,
    setup: ConversationSetup,
    *,
    practice_session_id: str,
    attempt_number: int,
) -> CreateConversationResponse:
    remaining = await rpc_consume_credit(user_id)
    if remaining is None:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={"code": "no_credits", "message": "No credits remaining"},
        )

    conversation_id: str | None = None
    try:
        briefing, briefing_data, character_sheet = _generate_create_artifacts(setup)
        sheet_dict = character_sheet.model_dump()
        conversation_summary = _conversation_summary_from_briefing(briefing_data)

        rows = await db_post(
            "conversations",
            _conversation_insert(
                user_id,
                setup,
                practice_session_id=practice_session_id,
                attempt_number=attempt_number,
                character_sheet=sheet_dict,
                conversation_summary=conversation_summary,
            ),
        )
        conversation_id = rows[0]["id"]

        await db_post(
            "messages",
            {
                "conversation_id": conversation_id,
                "role": "assistant",
                "content": json.dumps(briefing_data, ensure_ascii=False),
            },
        )

        return CreateConversationResponse(
            conversation_id=conversation_id,
            briefing=briefing,
            credits_remaining=remaining,
            difficulty=setup.difficulty,
            character_sheet=character_sheet,
        )
    except Exception:
        if conversation_id:
            await db_delete("conversations", {"id": f"eq.{conversation_id}"})
        await rpc_restore_credit(user_id)
        raise


@router.post("", response_model=CreateConversationResponse)
async def create_conversation(
    request: Request,
    user_id: str = Depends(get_current_user_id),
):
    try:
        raw = await request.json()
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON body",
        ) from exc

    if not isinstance(raw, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON body",
        )

    retry_id = _extract_retry_id(request, raw)
    if retry_id is not None:
        try:
            retry_body = RetryConversationRequest.model_validate(
                {"retry_of_conversation_id": retry_id}
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=exc.errors(),
            ) from exc
        return await _create_retry(retry_body.retry_of_conversation_id, user_id)

    try:
        new_body = NewConversationRequest.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc

    setup = _setup_from_request(new_body)
    return await _create_conversation_with_briefing(
        user_id,
        setup,
        practice_session_id=str(uuid.uuid4()),
        attempt_number=1,
    )


async def _create_retry(
    source_id: UUID,
    user_id: str,
) -> CreateConversationResponse:
    source = await _load_owned_conversation(source_id, user_id)

    if source.get("status") != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only retry a completed conversation",
        )

    practice_session_id = source.get("practice_session_id")
    if not practice_session_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source conversation has no practice session",
        )

    setup = _setup_from_row(source)
    next_attempt = await _max_attempt_number(str(practice_session_id)) + 1

    return await _create_conversation_with_briefing(
        user_id,
        setup,
        practice_session_id=str(practice_session_id),
        attempt_number=next_attempt,
    )


@router.post("/{conversation_id}/messages", response_model=SendMessageResponse)
async def send_message(
    conversation_id: str,
    body: SendMessageRequest,
    user_id: str = Depends(get_current_user_id),
):
    convs = await db_get(
        "conversations",
        {"id": f"eq.{conversation_id}", "user_id": f"eq.{user_id}", "select": "*"},
    )
    if not convs:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv = convs[0]
    if conv["status"] != "active":
        raise HTTPException(status_code=400, detail="Conversation is not active")

    setup = _setup_from_row(conv)
    difficulty = int(conv.get("difficulty") or setup.difficulty)
    character_sheet = await _ensure_character_sheet(conv)

    await db_post(
        "messages",
        {
            "conversation_id": conversation_id,
            "role": "user",
            "content": body.content,
        },
    )

    updated_sheet = merge_correction_into_sheet(character_sheet, body.content)
    if updated_sheet != character_sheet:
        character_sheet = updated_sheet
        await db_patch(
            "conversations",
            {"character_sheet": character_sheet},
            {"id": f"eq.{conversation_id}"},
        )
        conv["character_sheet"] = character_sheet

    history = await db_get(
        "messages",
        {
            "conversation_id": f"eq.{conversation_id}",
            "order": "created_at.asc",
            "select": "role,content",
        },
    )
    history = history[-MAX_HISTORY:]
    conversation_summary = _conversation_summary_for_prompt(conv, history)

    exchange_count = count_exchanges(history)
    turn_count = count_turns(history)

    last_two = last_assistant_replies(history, 2)
    loop_detected = (
        exchange_count >= 2 and len(last_two) >= 2 and detect_repetition(last_two)
    )

    forced_max = exchange_count >= SOFT_MAX_EXCHANGES
    loop_block = loop_detected_block() if loop_detected and not forced_max else None

    system_blocks = _simulation_system_blocks(
        setup,
        difficulty,
        character_sheet,
        conversation_summary=conversation_summary,
        loop_block=loop_block,
        force_closing=forced_max,
    )

    llm_messages = _history_to_llm_messages(
        history,
        system_blocks,
    )

    assistant_text, agreement_reached = _simulation_turn(
        llm_messages,
        other_person_role=setup.other_person_role,
        temperature=0.7,
    )

    prev_assistant = last_two[-1] if last_two else ""
    if prev_assistant and similarity(assistant_text, prev_assistant) >= 0.75:
        retry_messages = [
            *llm_messages,
            {"role": "assistant", "content": assistant_text},
            {"role": "system", "content": stronger_close_instruction()},
        ]
        assistant_text, agreement_reached = _simulation_turn(
            retry_messages,
            other_person_role=setup.other_person_role,
            temperature=0.65,
        )

    response_similar = bool(
        prev_assistant and similarity(assistant_text, prev_assistant) >= 0.75
    )

    assistant_rows = await db_post(
        "messages",
        {
            "conversation_id": conversation_id,
            "role": "assistant",
            "content": assistant_text,
        },
    )

    history_with_reply = [
        *history,
        {"role": "assistant", "content": assistant_text},
    ]
    exchange_count = count_exchanges(history_with_reply)
    turn_count = count_turns(history_with_reply)

    should_end, end_reason, suggested_action = compute_should_end(
        exchange_count,
        assistant_text,
        loop_detected=loop_detected,
        forced_max=forced_max,
        response_similar_to_previous=response_similar,
        messages=history_with_reply,
        agreement_reached=agreement_reached,
    )

    return SendMessageResponse(
        assistant_message=assistant_text,
        message_id=assistant_rows[0]["id"],
        turn_count=turn_count,
        exchange_count=exchange_count,
        should_end=should_end,
        end_reason=end_reason,
        suggested_user_action=suggested_action,
    )


@router.post("/{conversation_id}/finish", response_model=FinishConversationResponse)
async def finish_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
):
    convs = await db_get(
        "conversations",
        {"id": f"eq.{conversation_id}", "user_id": f"eq.{user_id}", "select": "*"},
    )
    if not convs:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv = convs[0]

    messages = await db_get(
        "messages",
        {
            "conversation_id": f"eq.{conversation_id}",
            "order": "created_at.asc",
            "select": "role,content",
        },
    )
    if count_exchanges(messages) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Need at least 2 exchanges before feedback",
        )

    existing = await db_get(
        "feedback_reports",
        {"conversation_id": f"eq.{conversation_id}", "select": "*"},
    )
    if existing:
        return _feedback_response(conversation_id, existing[0])

    dialogue_messages = [
        m
        for m in messages
        if m.get("role") in ("user", "assistant")
    ]
    dialogue = format_dialogue_for_llm(dialogue_messages)

    setup = _setup_from_row(conv)
    feedback_user_content = (
        f"Practice context: {setup.situation_context}\n"
        f"User's goal: {setup.goal}\n"
        f"Desired tone for the User: {setup.desired_tone}\n"
        f"The role-played \"Other person\" is: {setup.other_person_role}.\n\n"
        "Transcript (the human practicing is \"User\"; "
        "\"Other person\" is the role-play character):\n"
        f"{dialogue}"
    )

    feedback_messages: list[dict[str, str]] = [
        {"role": "system", "content": feedback_system_prompt(setup)},
        {"role": "user", "content": feedback_user_content},
    ]
    try:
        feedback_data = chat_completion_json(feedback_messages, temperature=0.4)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "feedback_generation_failed",
                "message": "Could not generate feedback. Please try again.",
            },
        ) from exc

    script = normalize_final_script(feedback_data.get("final_script"))
    if not final_script_has_content(script):
        try:
            feedback_data = chat_completion_json(
                [
                    *feedback_messages,
                    {"role": "system", "content": final_script_retry_instruction(setup.language)},
                ],
                temperature=0.35,
            )
            script = normalize_final_script(feedback_data.get("final_script"))
        except Exception:
            pass
    feedback_data["final_script"] = script

    payload = _feedback_payload(conversation_id, feedback_data)

    try:
        await db_post("feedback_reports", payload)
    except Exception as exc:
        # If the user double-clicked finish or the client retried, another request may
        # have created the report between our initial read and insert. Return it.
        existing = await db_get(
            "feedback_reports",
            {"conversation_id": f"eq.{conversation_id}", "select": "*"},
        )
        if existing:
            return _feedback_response(conversation_id, existing[0])
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "feedback_save_failed",
                "message": "Could not save feedback. Please try again.",
            },
        ) from exc

    try:
        await db_patch(
            "conversations",
            {"status": "completed"},
            {"id": f"eq.{conversation_id}"},
        )
    except Exception:
        # Feedback is the user-facing artifact. If it was saved, let the client
        # reach results instead of turning a status retry issue into a 500.
        pass

    return _feedback_response(conversation_id, payload)
