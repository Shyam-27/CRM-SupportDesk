from datetime import datetime
import re
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import UserRole

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LoginRequest(BaseModel):
    """Credentials payload for POST /api/v1/auth/login."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_and_normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not EMAIL_REGEX.match(normalized):
            raise ValueError("Invalid email address format.")
        return normalized


class UserProfileResponse(BaseModel):
    """Safe authenticated user profile (never includes password_hash or token_version)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    company_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    is_active: bool
    is_available: bool
    created_at: datetime


class AuthTokenResponse(BaseModel):
    """Access token response; refresh token is strictly delivered via HttpOnly cookie."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfileResponse


class LogoutResponse(BaseModel):
    """Confirmation payload after logout and token revocation."""

    message: str = "Successfully logged out."
