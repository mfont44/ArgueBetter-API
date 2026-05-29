from typing import Literal

OutputLanguage = Literal["ca", "es", "en"]

LANGUAGE_LABELS: dict[str, str] = {
    "ca": "Catalan",
    "es": "Castellano",
    "en": "English",
}


def output_language_instruction(code: str) -> str:
    label = LANGUAGE_LABELS.get(code, "English")
    return (
        f"Output language: {label}. "
        f"ALL user-facing strings MUST be in {label}. Do NOT translate."
    )
