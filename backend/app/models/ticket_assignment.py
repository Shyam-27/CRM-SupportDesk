import uuid
from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import AssignmentType
from app.models.mixins import UUIDPrimaryKeyMixin, enum_type, utc_now

if TYPE_CHECKING:
    from app.models.ticket import Ticket
    from app.models.user import User


class TicketAssignment(UUIDPrimaryKeyMixin, Base):
    """Assignment audit log with partial unique index preventing concurrent active owners."""

    __tablename__ = "ticket_assignments"
    __table_args__ = (
        Index(
            "uq_active_ticket_assignment",
            "ticket_id",
            unique=True,
            postgresql_where=sa.text("is_active IS TRUE"),
        ),
        Index("ix_ticket_assignments_agent_active", "agent_id", "is_active"),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assignment_type: Mapped[AssignmentType] = mapped_column(
        enum_type(AssignmentType, "assignment_type"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    unassigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    ticket: Mapped["Ticket"] = relationship(back_populates="assignments")
    agent: Mapped["User"] = relationship(foreign_keys=[agent_id])
    assigned_by: Mapped["User | None"] = relationship(foreign_keys=[assigned_by_id])
