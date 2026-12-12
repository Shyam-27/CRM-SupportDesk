from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import TicketCategory, TicketPriority, TicketStatus
from app.schemas.common import validate_and_normalize_email


class ContactCreateRequest(BaseModel):
    """Staff payload for creating a contact under a specific company."""

    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID
    full_name: str = Field(..., min_length=2, max_length=150)
    email: str = Field(..., min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    job_title: str | None = Field(default=None, max_length=100)
    is_active: bool = True

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return validate_and_normalize_email(value)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class ContactUpdateRequest(BaseModel):
    """Staff payload for updating contact metadata (company reassignment prohibited)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    job_title: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_and_normalize_email(value)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class ContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    job_title: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ContactListResponse(BaseModel):
    items: list[ContactResponse]
    total: int


class ContactTicketSummaryResponse(BaseModel):
    """Read-only ticket history summary for a contact."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_number: str
    company_id: uuid.UUID
    title: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    created_at: datetime
    resolved_at: datetime | None


class ContactTicketHistoryResponse(BaseModel):
    contact: ContactResponse
    tickets: list[ContactTicketSummaryResponse]
