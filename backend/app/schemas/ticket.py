from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import (
    TicketCategory,
    TicketPriority,
    TicketStatus,
    UserRole,
)


class TicketCreateRequest(BaseModel):
    """Payload for creating a new support ticket."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=3, max_length=10000)
    category: TicketCategory = TicketCategory.GENERAL
    priority: TicketPriority = TicketPriority.MEDIUM
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    auto_assign: bool = False

    @field_validator("title", "description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Field must contain at least 3 non-whitespace characters.")
        return cleaned


class TicketUpdateRequest(BaseModel):
    """Staff payload for updating ticket attributes or status with optimistic locking."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(..., ge=1)
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=3, max_length=10000)
    category: TicketCategory | None = None
    priority: TicketPriority | None = None
    status: TicketStatus | None = None

    @field_validator("title", "description")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Field must contain at least 3 non-whitespace characters.")
        return cleaned


class TicketAssignRequest(BaseModel):
    """Assignment request supporting manual, round_robin, and agent self-claim modes."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(..., ge=1)
    mode: Literal["manual", "round_robin", "claim"]
    agent_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def validate_mode_agent(self) -> "TicketAssignRequest":
        if self.mode == "manual" and self.agent_id is None:
            raise ValueError("agent_id is required when mode is 'manual'.")
        if self.mode == "round_robin" and self.agent_id is not None:
            raise ValueError("agent_id must be omitted when mode is 'round_robin'.")
        return self


class TicketReopenRequest(BaseModel):
    """Payload for reopening a resolved ticket within 7 days."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(..., ge=1)
    reason: str | None = Field(default=None, max_length=500)


class TicketCloseRequest(BaseModel):
    """Payload for manually closing a resolved ticket."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(..., ge=1)


class TicketCommentCreateRequest(BaseModel):
    """Payload for adding a public reply or staff-only internal note."""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(..., min_length=1, max_length=10000)
    is_internal: bool = False

    @field_validator("body")
    @classmethod
    def strip_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment body cannot be blank.")
        return cleaned


class SLATrackingSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    policy_name: str
    snapshot_first_response_minutes: int
    snapshot_resolution_minutes: int
    first_response_due_at: datetime
    first_responded_at: datetime | None
    first_response_breached: bool
    resolution_due_at: datetime
    resolved_at: datetime | None
    resolution_breached: bool
    is_paused: bool
    paused_at: datetime | None
    total_paused_seconds: int
    escalated_at: datetime | None


class TicketCommentResponse(BaseModel):
    id: uuid.UUID
    ticket_id: uuid.UUID
    author_id: uuid.UUID
    author_name: str
    author_role: UserRole
    body: str
    is_internal: bool
    created_at: datetime


class TicketHistoryResponse(BaseModel):
    id: uuid.UUID
    ticket_id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_name: str | None
    event_type: str
    field_name: str | None
    old_value: str | None
    new_value: str | None
    metadata_json: dict[str, Any] | None
    created_at: datetime


class TicketAttachmentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    original_filename: str
    content_type: str
    file_size_bytes: int
    created_at: datetime


class TicketSummaryResponse(BaseModel):
    id: uuid.UUID
    ticket_number: str
    company_id: uuid.UUID
    company_name: str
    contact_id: uuid.UUID
    contact_name: str
    created_by_id: uuid.UUID
    assigned_to_id: uuid.UUID | None
    assigned_to_name: str | None
    title: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    version: int
    first_responded_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    reopened_count: int
    created_at: datetime
    updated_at: datetime
    sla_tracking: SLATrackingSummaryResponse | None


class TicketDetailResponse(TicketSummaryResponse):
    description: str
    comments: list[TicketCommentResponse]
    history: list[TicketHistoryResponse]
    attachments: list[TicketAttachmentSummaryResponse]


class TicketListResponse(BaseModel):
    items: list[TicketSummaryResponse]
    total: int
