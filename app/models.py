from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.language import OutputLanguage


EndReason = Literal[
    "natural_closure", "max_exchanges", "stalemate", "goal_reached"
]


class CharacterSheet(BaseModel):
    display_name: str | None = None
    role: str = ""
    traits: list[str] = Field(default_factory=list)
    profile_summary: str = ""
    motivation_one_liner: str = ""
    speech_style: str = ""
    likely_objections: list[str] = Field(default_factory=list)
    red_lines: list[str] = Field(default_factory=list)
    de_escalation_triggers: list[str] = Field(default_factory=list)
    forbidden_inventions: list[str] = Field(default_factory=list)
    user_goal_one_liner: str = ""
    other_person_obligations: list[str] = Field(default_factory=list)
    who_owes_whom: str = ""
    key_facts: list[str] = Field(default_factory=list)


class RetryConversationRequest(BaseModel):
    """Body when practicing again with the same setup."""

    model_config = ConfigDict(extra="ignore")

    retry_of_conversation_id: UUID


class NewConversationRequest(BaseModel):
    """Body when starting a new practice session."""

    category: str
    title: str
    situation_context: str
    goal: str
    fear: str | None = None
    desired_tone: str
    other_person_role: str
    other_person_profile: str
    personality_tags: list[str] = Field(default_factory=list)
    difficulty: int = Field(default=3, ge=1, le=5)
    language: OutputLanguage = "en"


@dataclass(frozen=True)
class ConversationSetup:
    category: str
    title: str
    situation_context: str
    goal: str
    fear: str | None
    desired_tone: str
    other_person_role: str
    other_person_profile: str
    personality_tags: list[str]
    difficulty: int = 3
    language: str = "en"


class BriefingResponse(BaseModel):
    summary: str
    objective: str
    risks: list[str]
    key_points: list[str]
    suggested_opener: str


class CreateConversationResponse(BaseModel):
    conversation_id: str
    briefing: BriefingResponse
    credits_remaining: int | None = None
    difficulty: int = 3
    character_sheet: CharacterSheet


class SendMessageRequest(BaseModel):
    content: str


class SendMessageResponse(BaseModel):
    assistant_message: str
    message_id: str
    turn_count: int
    exchange_count: int
    should_end: bool
    end_reason: EndReason | None = None
    suggested_user_action: str | None = None


class FinishConversationResponse(BaseModel):
    conversation_id: str
    clarity_score: int
    assertiveness_score: int
    empathy_score: int
    boundaries_score: int
    summary: str
    strengths: list[str]
    improvements: list[str]
    final_script: dict


class HealthResponse(BaseModel):
    status: str = "ok"


class DeleteAccountResponse(BaseModel):
    success: bool = True
    message: str = "Account deleted successfully"


class CheckoutRequest(BaseModel):
    interval: Literal["month", "year"]


class BillingUrlResponse(BaseModel):
    url: str


class BillingStatusResponse(BaseModel):
    plan: str | None = None
    credits: int | None = None
    subscription_status: str | None = None
    billing_interval: str | None = None
    current_period_end: str | None = None
