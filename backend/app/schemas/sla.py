from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import TicketPriority, TicketStatus


class SLAPolicyCreateRequest(BaseModel):
    """Admin payload to create an SLA policy for a priority."""

    model_config = ConfigDict(extra="forbid")

    priority: TicketPriority
    name: str = Field(..., min_length=2, max_length=100)
    first_response_minutes: int = Field(..., gt=0)
    resolution_minutes: int = Field(..., gt=0)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_minutes_order(self) -> "SLAPolicyCreateRequest":
        if self.resolution_minutes < self.first_response_minutes:
            raise ValueError(
                "resolution_minutes must be greater than or equal to first_response_minutes."
            )
        return self


class SLAPolicyUpdateRequest(BaseModel):
    """Admin payload to update SLA policy targets (applies to new tickets only)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=100)
    first_response_minutes: int | None = Field(default=None, gt=0)
    resolution_minutes: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class SLAPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    priority: TicketPriority
    name: str
    first_response_minutes: int
    resolution_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TicketSLAStatusResponse(BaseModel):
    """Per-ticket SLA tracking status using snapshotted policy targets."""

    ticket_id: uuid.UUID
    ticket_number: str
    company_id: uuid.UUID
    priority: TicketPriority
    status: TicketStatus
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


class SLABreachListResponse(BaseModel):
    items: list[TicketSLAStatusResponse]
    total: int
