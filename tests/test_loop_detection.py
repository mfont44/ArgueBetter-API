from app.loop_detection import detect_repetition, similarity


def test_detect_repetition_identical():
    text = "I already told you we cannot approve that budget increase."
    assert detect_repetition([text, text]) is True


def test_detect_repetition_different():
    a = "I already told you we cannot approve that budget increase."
    b = "Fine, let's schedule a follow-up next week and revisit numbers."
    assert detect_repetition([a, b]) is False


def test_similarity_range():
    assert 0 <= similarity("hello world", "hello world") <= 1
