"""Simulation tuning constants and difficulty behavior matrix."""

MIN_EXCHANGES_FOR_END = 4
MIN_EXCHANGES_FOR_GOAL_REACHED = 2
SOFT_MAX_EXCHANGES = 12
MAX_HISTORY = 20

DIFFICULTY_BEHAVIOR: dict[int, str] = {
    1: (
        "Easy: Listen, ask clarifying questions, concede when the user is reasonable; "
        "few new objections."
    ),
    2: (
        "Light resistance: one objection, then open doors to agreement."
    ),
    3: (
        "Balanced (default): realistic pushback — at least one beat of resistance or "
        "a brief excuse/question before agreeing to pay or concede; do not offer full "
        "payment on the first exchange if the user only opens the topic."
    ),
    4: (
        "More reluctant: change topic, ask for proof, hold your ground longer."
    ),
    5: (
        "Hard: very defensive, but you must still be able to reach a closing point "
        "if the user persists well (no infinite blocking). "
        "After 2-3 exchanges where the user keeps a clear, respectful stance, offer "
        "a partial concession or 'I'll think about it / let's talk tomorrow'. "
        "Do not escalate aggression without new provocation from the user."
    ),
}

GOAL_REACHED_ASSISTANT_PATTERNS = [
    r"\b(bizum|revolut|transfer[eè]ncia|transfer)\b",
    r"\b(t['']?envio|te lo envio|te lo envío|envio ara|enviaré|fer-ho ara)\b",
    r"\b(ara mateix|right now|ahora mismo)\b.*\b(envio|enviar|passar|send)\b",
    r"\b(genial|perfecte|perfecto|d['']?acord).{0,40}\b(bizum|envio|enviar)\b",
]

GOAL_REACHED_USER_ACCEPT_PATTERNS = [
    r"\b(va b[eé]|vale|ok|d['']?acord|sí|si|yes|perfecte|perfecto|genial)\b",
    r"\b(ara mateix|right now|ahora)\b",
    r"\b(bizum|revolut)\b",
]

CLOSING_PHRASE_PATTERNS = [
    r"\b(let'?s talk tomorrow|talk tomorrow|speak tomorrow)\b",
    r"\b(i'?ll think about it|need to think|think about it)\b",
    r"\b(let'?s leave it|leave it there|leave it at that)\b",
    r"\b(we'?re done|that'?s all for now|goodbye|bye for now)\b",
    r"\b(let'?s pick this up|pick this up later)\b",
    r"\b(agreed then|we'?re agreed|that works for me)\b",
    r"\b(i have to go|got to run|need to go)\b",
]
