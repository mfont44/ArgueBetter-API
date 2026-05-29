from app.feedback_normalize import (
    FINAL_SCRIPT_KEYS,
    final_script_has_content,
    final_script_retry_instruction,
    normalize_final_script,
)


BAR_SCRIPT = (
    "Ei, quan anem al bar, m'agradaria que demanis alguna cosa, perquè tots contribuïm "
    "i és una qüestió de respecte. Si no ho fas, em sento incòmode i crec que els altres "
    "també. La propera vegada, si pots demanar una beguda, ho agrairia molt."
)


def test_legacy_string_splits_into_structured_script():
    script = normalize_final_script(BAR_SCRIPT)

    assert set(script.keys()) == set(FINAL_SCRIPT_KEYS)
    assert script["opening"].startswith("Ei, quan anem al bar")
    assert len(script["key_points"]) >= 1
    assert "La propera vegada" in script["closing"] or script["closing"]
    assert script["whatsapp_short"]
    assert script["email_formal"] == BAR_SCRIPT
    assert final_script_has_content(script)


def test_dict_with_camel_case_aliases():
    script = normalize_final_script(
        {
            "opening": "Hola",
            "keyPoints": ["Punt A", "Punt B"],
            "ifPushback": ["D'acord, ho entenc"],
            "closing": "Fins aviat",
            "whatsappShort": "Hola, cal parlar.",
            "emailFormal": "Benvolgut/da,\n\nCal parlar.\n\nAtentament",
        }
    )

    assert script["opening"] == "Hola"
    assert script["key_points"] == ["Punt A", "Punt B"]
    assert script["if_pushback"] == ["D'acord, ho entenc"]
    assert script["whatsapp_short"] == "Hola, cal parlar."


def test_empty_string_returns_empty_structure():
    script = normalize_final_script("")

    assert script["opening"] == ""
    assert script["key_points"] == []
    assert not final_script_has_content(script)


def test_final_script_retry_instruction_reminds_output_language():
    instruction = final_script_retry_instruction("ca")
    assert "Output language: Catalan" in instruction
    assert "Do NOT translate" in instruction


def test_feedback_payload_normalizes_string_via_router_helpers():
    from app.routers.conversations import _feedback_payload

    payload = _feedback_payload(
        "conv-id",
        {
            "clarity_score": 5,
            "final_script": BAR_SCRIPT,
            "strengths": [],
            "improvements": [],
        },
    )

    assert isinstance(payload["final_script"], dict)
    assert payload["final_script"]["key_points"]
    assert payload["final_script"]["opening"]
