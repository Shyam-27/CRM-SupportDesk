import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import UserRole
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_type

if TYPE_CHECKING:
    from app.models.company import Company
    from app.models.contact import Contact
    from app.models.notification import Notification
    from app.models.refresh_token import RefreshToken
    from app.models.ticket import Ticket


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authenticated user across customer and internal support staff roles."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(role = 'customer' AND company_id IS NOT NULL) OR "
            "(role <> 'customer' AND company_id IS NULL)",
            name="ck_users_role_company_consistency",
        ),
        CheckConstraint(
            "contact_id IS NULL OR role = 'customer'",
            name="ck_users_contact_customer_only",
        ),
        ForeignKeyConstraint(
            ["company_id", "contact_id"],
            ["contacts.company_id", "contacts.id"],
            name="fk_users_company_contact",
            ondelete="SET NULL",
        ),
        Index(
            "ix_users_role_active_avail",
            "role",
            "is_active",
            "is_available",
            "last_assigned_at",
        ),
        Index("ix_users_company_id", "company_id"),
    )

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        enum_type(UserRole, "user_role"),
        nullable=False,
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=True,
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    last_assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    token_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    company: Mapped["Company | None"] = relationship(back_populates="users")
    contact: Mapped["Contact | None"] = relationship(
        back_populates="user_account",
        foreign_keys=[contact_id],
        overlaps="company,users",
    )
    created_tickets: Mapped[list["Ticket"]] = relationship(
        back_populates="created_by",
        foreign_keys="Ticket.created_by_id",
    )
    assigned_tickets: Mapped[list["Ticket"]] = relationship(
        back_populates="assigned_to",
        foreign_keys="Ticket.assigned_to_id",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
