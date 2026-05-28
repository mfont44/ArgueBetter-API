import json

from app.session_metrics import (
    count_exchanges,
    count_turns,
    is_briefing_message,
)


def _briefing():
    return {
        "role": "assistant",
        "content": json.dumps(
            {
                "summary": "s",
                "objective": "o",
                "risks": [],
                "key_points": [],
                "suggested_opener": "Hi there",
            }
        ),
    }


def test_is_briefing_message():
    assert is_briefing_message(_briefing()) is True
    assert is_briefing_message({"role": "assistant", "content": "Hello"}) is False


def test_count_excludes_briefing():
    messages = [
        _briefing(),
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
    ]
    assert count_exchanges(messages) == 2
    assert count_turns(messages) == 3
