import uuid
from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import TicketCategory, TicketPriority, TicketStatus
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_type

if TYPE_CHECKING:
    from app.models.ai_analysis import AIAnalysis
    from app.models.company import Company
    from app.models.contact import Contact
    from app.models.notification import Notification
    from app.models.sla_tracking import SLATracking
    from app.models.ticket_assignment import TicketAssignment
    from app.models.ticket_attachment import TicketAttachment
    from app.models.ticket_comment import TicketComment
    from app.models.ticket_history import TicketHistory
    from app.models.user import User

ticket_number_seq = Sequence("ticket_number_seq", start=1, metadata=Base.metadata)


class Ticket(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Core multi-tenant support ticket entity with optimistic locking."""

    __tablename__ = "tickets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "contact_id"],
            ["contacts.company_id", "contacts.id"],
            name="fk_tickets_company_contact",
            ondelete="RESTRICT",
        ),
        CheckConstraint("version >= 1", name="ck_tickets_version_positive"),
        CheckConstraint(
            "reopened_count >= 0",
            name="ck_tickets_reopened_count_non_negative",
        ),
        Index("ix_tickets_company_status", "company_id", "status"),
        Index("ix_tickets_assigned_status", "assigned_to_id", "status"),
        Index("ix_tickets_status_priority", "status", "priority"),
        Index("ix_tickets_created_at", sa.text("created_at DESC")),
    )

    ticket_number: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        unique=True,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[TicketCategory] = mapped_column(
        enum_type(TicketCategory, "ticket_category"),
        nullable=False,
        default=TicketCategory.GENERAL,
        server_default=text("'general'"),
    )
    priority: Mapped[TicketPriority] = mapped_column(
        enum_type(TicketPriority, "ticket_priority"),
        nullable=False,
        default=TicketPriority.MEDIUM,
        server_default=text("'medium'"),
    )
    status: Mapped[TicketStatus] = mapped_column(
        enum_type(TicketStatus, "ticket_status"),
        nullable=False,
        default=TicketStatus.NEW,
        server_default=text("'new'"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    first_responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reopened_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    company: Mapped["Company"] = relationship(back_populates="tickets")
    contact: Mapped["Contact"] = relationship(
        back_populates="tickets",
        foreign_keys=[contact_id],
        overlaps="company,tickets",
    )
    created_by: Mapped["User"] = relationship(
        back_populates="created_tickets",
        foreign_keys=[created_by_id],
    )
    assigned_to: Mapped["User | None"] = relationship(
        back_populates="assigned_tickets",
        foreign_keys=[assigned_to_id],
    )
    comments: Mapped[list["TicketComment"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
    attachments: Mapped[list["TicketAttachment"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
    assignments: Mapped[list["TicketAssignment"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
    sla_tracking: Mapped["SLATracking | None"] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        uselist=False,
    )
    history: Mapped[list["TicketHistory"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
    ai_analyses: Mapped[list["AIAnalysis"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
