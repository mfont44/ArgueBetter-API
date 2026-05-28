import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.llm import (
    JsonCompletionError,
    chat_completion_json,
    chat_completion_simulation_turn,
)


def _choice(content: str, finish_reason: str = "stop"):
    return SimpleNamespace(
        message=SimpleNamespace(content=content),
        finish_reason=finish_reason,
    )


def _response(*choices):
    return SimpleNamespace(choices=list(choices))


@patch("app.llm._create_chat_completion")
def test_chat_completion_json_parses_valid_response(mock_create):
    mock_create.return_value = _response(_choice('{"ok": true}'))

    result = chat_completion_json([{"role": "user", "content": "hi"}])

    assert result == {"ok": True}
    mock_create.assert_called_once()
    assert mock_create.call_args.kwargs["response_format"] == {
        "type": "json_object"
    }


@patch("app.llm._create_chat_completion")
def test_chat_completion_json_strips_markdown_fences(mock_create):
    mock_create.return_value = _response(
        _choice('```json\n{"ok": true}\n```')
    )

    result = chat_completion_json([{"role": "user", "content": "hi"}])

    assert result == {"ok": True}


@patch("app.llm._create_chat_completion")
def test_chat_completion_json_retries_on_invalid_json(mock_create):
    mock_create.side_effect = [
        _response(_choice('{"broken": "unterminated', finish_reason="stop")),
        _response(_choice('{"ok": true}')),
    ]

    result = chat_completion_json(
        [{"role": "user", "content": "hi"}],
        max_retries=2,
    )

    assert result == {"ok": True}
    assert mock_create.call_count == 2


@patch("app.llm._create_chat_completion")
def test_chat_completion_json_raises_after_retries_exhausted(mock_create):
    mock_create.return_value = _response(
        _choice('{"broken": "unterminated', finish_reason="stop")
    )

    with pytest.raises(JsonCompletionError):
        chat_completion_json(
            [{"role": "user", "content": "hi"}],
            max_retries=1,
        )

    assert mock_create.call_count == 2


@patch("app.llm._create_chat_completion")
def test_chat_completion_json_bumps_tokens_when_truncated(mock_create):
    mock_create.side_effect = [
        _response(_choice('{"broken": "', finish_reason="length")),
        _response(_choice('{"ok": true}')),
    ]

    with patch("app.llm.settings") as mock_settings:
        mock_settings.groq_max_completion_tokens = 2048
        result = chat_completion_json(
            [{"role": "user", "content": "hi"}],
            max_tokens=1536,
            max_retries=1,
        )

    assert result == {"ok": True}
    assert mock_create.call_count == 2
    first_tokens = mock_create.call_args_list[0].kwargs["max_tokens"]
    second_tokens = mock_create.call_args_list[1].kwargs["max_tokens"]
    assert second_tokens == first_tokens + 512


@patch("app.llm._create_chat_completion")
def test_chat_completion_simulation_turn_parses_valid_response(mock_create):
    payload = {
        "reply": "D'acord, ho farem.",
        "agreement_reached": True,
    }
    mock_create.return_value = _response(_choice(json.dumps(payload)))

    result = chat_completion_simulation_turn([{"role": "user", "content": "hi"}])

    assert result["reply"] == "D'acord, ho farem."
    assert result["agreement_reached"] is True
    mock_create.assert_called_once()
    assert mock_create.call_args.kwargs["response_format"] == {
        "type": "json_object"
    }
    assert mock_create.call_args.kwargs["max_tokens"] == 512


@patch("app.llm._create_chat_completion")
def test_chat_completion_simulation_turn_strips_markdown_fences(mock_create):
    payload = {"reply": "Ok.", "agreement_reached": False}
    mock_create.return_value = _response(
        _choice(f"```json\n{json.dumps(payload)}\n```")
    )

    result = chat_completion_simulation_turn([{"role": "user", "content": "hi"}])

    assert result == payload


@patch("app.llm._create_chat_completion")
def test_chat_completion_simulation_turn_fallback_on_invalid_json(mock_create):
    mock_create.return_value = _response(_choice("plain text reply"))

    result = chat_completion_simulation_turn([{"role": "user", "content": "hi"}])

    assert result == {"reply": "plain text reply", "agreement_reached": False}
