import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import UserRole
from app.schemas.auth import UserProfileResponse
from app.schemas.common import validate_and_normalize_email


class UserCreateRequest(BaseModel):
    """Admin-only payload for creating a staff or company-linked customer user."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    is_active: bool = True
    is_available: bool = True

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

    @model_validator(mode="after")
    def validate_role_company_rules(self) -> "UserCreateRequest":
        if self.role == UserRole.CUSTOMER and self.company_id is None:
            raise ValueError("Customer accounts must specify a company_id.")
        if self.role != UserRole.CUSTOMER and self.company_id is not None:
            raise ValueError("Staff accounts must not be bound to a company_id.")
        if self.role != UserRole.CUSTOMER and self.contact_id is not None:
            raise ValueError("Only customer accounts may link a contact_id.")
        return self


class UserUpdateRequest(BaseModel):
    """Admin-only payload for updating user attributes, role, or activation state."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    role: UserRole | None = None
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    is_active: bool | None = None
    is_available: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class AvailabilityUpdateRequest(BaseModel):
    """Payload for an agent/team lead toggling their round-robin availability."""

    model_config = ConfigDict(extra="forbid")

    is_available: bool


class UserListResponse(BaseModel):
    items: list[UserProfileResponse]
    total: int
