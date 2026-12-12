from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CompanyCreateRequest(BaseModel):
    """Admin-only payload for creating a customer company."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=150)
    domain: str | None = Field(default=None, max_length=150)
    industry: str | None = Field(default=None, max_length=100)
    plan_tier: Literal["standard", "growth", "enterprise"] = "standard"
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Company name must be at least 2 characters.")
        return cleaned


class CompanyUpdateRequest(BaseModel):
    """Admin-only payload for updating company details."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    domain: str | None = Field(default=None, max_length=150)
    industry: str | None = Field(default=None, max_length=100)
    plan_tier: Literal["standard", "growth", "enterprise"] | None = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Company name must be at least 2 characters.")
        return cleaned


class CompanyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    domain: str | None
    industry: str | None
    plan_tier: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CompanyListResponse(BaseModel):
    items: list[CompanyResponse]
    total: int
