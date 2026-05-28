from app.session_metrics import compute_should_end, detects_goal_reached


def test_min_exchanges_blocks_end():
    should_end, reason, action = compute_should_end(
        2, "Let's talk tomorrow.", loop_detected=False
    )
    assert should_end is False
    assert reason is None
    assert action is None


def test_forced_max():
    should_end, reason, action = compute_should_end(
        12, "Okay.", forced_max=True
    )
    assert should_end is True
    assert reason == "max_exchanges"
    assert action == "finish"


def test_natural_closure_after_min():
    should_end, reason, action = compute_should_end(
        5, "I'll think about it and we can talk tomorrow.",
    )
    assert should_end is True
    assert reason == "natural_closure"
    assert action == "finish"


def test_goal_reached_on_payment_agreement():
    history = [
        {"role": "user", "content": "Un bizzum mateix va be"},
        {"role": "assistant", "content": "Genial! M'ho faig servir per Bizum ara mateix."},
    ]
    assert detects_goal_reached(history[-1]["content"], history)
    should_end, reason, action = compute_should_end(
        3,
        history[-1]["content"],
        messages=history,
    )
    assert should_end is True
    assert reason == "goal_reached"
    assert action == "finish"


def test_goal_reached_from_agreement_reached_flag():
    reply = (
        "D'acord, procedirem a retornar totes les etiquetes. "
        "La recollida es farà dins de 48 hores."
    )
    should_end, reason, action = compute_should_end(
        3,
        reply,
        agreement_reached=True,
    )
    assert should_end is True
    assert reason == "goal_reached"
    assert action == "finish"


def test_agreement_reached_blocked_at_exchange_1():
    should_end, reason, action = compute_should_end(
        1,
        "D'acord, ho farem.",
        agreement_reached=True,
    )
    assert should_end is False
    assert reason is None
    assert action is None


def test_goal_reached_regex_fallback_when_flag_false():
    history = [
        {"role": "user", "content": "Un bizzum mateix va be"},
        {"role": "assistant", "content": "Genial! M'ho faig servir per Bizum ara mateix."},
    ]
    assistant = history[-1]["content"]
    should_end, reason, action = compute_should_end(
        3,
        assistant,
        messages=history,
        agreement_reached=False,
    )
    assert should_end is True
    assert reason == "goal_reached"
