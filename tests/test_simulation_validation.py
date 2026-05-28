from app.simulation_validation import (
    advises_user_payment_against_obligations,
    mentions_remainder_not_in_facts,
    reply_violates_immutable_facts,
)

_BAD_REPLY = (
    "Entenc. Podem deixar-ho en dues parts: 20 € ara i la resta quan tinguis "
    "una mica més d'efectiu? Això et dóna temps per estalviar sense haver de pagar tot d'un cop."
)

_GOOD_REPLY = (
    "D'acord, ho entenc. Quan pugui et pago els 20€ sencers. "
    "Em va bé fer-ho la setmana que ve si et sembla bé."
)

_SHEET = {
    "key_facts": [
        "Friend owes user 20€ for gas",
        "The setup mentions a specific amount (20€); treat it as the full obligation.",
    ],
    "other_person_obligations": [
        "As the Friend, you owe the user what the setup describes.",
    ],
}


def test_detects_remainder_in_bad_transcript_reply():
    assert mentions_remainder_not_in_facts(_BAD_REPLY, _SHEET["key_facts"])


def test_detects_advice_to_user_as_debtor():
    assert advises_user_payment_against_obligations(
        _BAD_REPLY,
        _SHEET["other_person_obligations"],
        _SHEET["key_facts"],
    )


def test_good_reply_passes_validator():
    assert not reply_violates_immutable_facts(_GOOD_REPLY, _SHEET)


def test_bad_reply_fails_validator():
    assert reply_violates_immutable_facts(_BAD_REPLY, _SHEET)
