from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import SentimentType, TicketCategory, TicketPriority


class AIPredictDraftRequest(BaseModel):
    """Payload for predicting category and priority from an unsaved ticket draft."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=3, max_length=10000)

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Field must contain at least 3 non-whitespace characters.")
        return cleaned


class AIDraftPredictionResponse(BaseModel):
    """Advisory triage predictions for ticket creation (never auto-applied)."""

    suggested_category: TicketCategory
    suggested_priority: TicketPriority
    sentiment: SentimentType
    is_urgent_flagged: bool
    confidence: float
    provider_used: str
    model_name: str | None
    is_fallback: bool
    reasoning: str


class AISuggestReplyRequest(BaseModel):
    """Optional parameters for generating an editable staff reply draft."""

    model_config = ConfigDict(extra="forbid")

    tone: Literal["professional", "empathetic", "concise"] = "professional"
    instructions: str | None = Field(default=None, max_length=1000)

    @field_validator("instructions")
    @classmethod
    def normalize_instructions(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AIAnalysisResponse(BaseModel):
    """Persisted AI classification, sentiment, urgency, and editable reply draft."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID
    suggested_category: str | None
    suggested_priority: str | None
    sentiment: SentimentType | None
    is_urgent_flagged: bool
    suggested_reply: str | None
    confidence: float | None
    provider_used: str
    model_name: str | None
    is_fallback: bool
    reasoning: str | None
    created_at: datetime


class AIAnalysisListResponse(BaseModel):
    """List of persisted AI analyses for a ticket."""

    items: list[AIAnalysisResponse]
    total: int
