import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.sla_policy import SLAPolicy
    from app.models.ticket import Ticket


class SLATracking(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-ticket SLA deadline tracking with snapshotted policy targets and pause state."""

    __tablename__ = "sla_tracking"
    __table_args__ = (
        CheckConstraint(
            "snapshot_first_response_minutes > 0",
            name="ck_sla_snapshot_first_response_positive",
        ),
        CheckConstraint(
            "snapshot_resolution_minutes >= snapshot_first_response_minutes",
            name="ck_sla_snapshot_resolution_ge_first_response",
        ),
        CheckConstraint(
            "total_paused_seconds >= 0",
            name="ck_sla_total_paused_non_negative",
        ),
        CheckConstraint(
            "(is_paused = FALSE AND paused_at IS NULL) OR "
            "(is_paused = TRUE AND paused_at IS NOT NULL)",
            name="ck_sla_pause_state_consistent",
        ),
        Index(
            "ix_sla_tracking_sweep",
            "is_paused",
            "first_response_breached",
            "first_response_due_at",
            "resolution_breached",
            "resolution_due_at",
        ),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sla_policies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    policy_name: Mapped[str] = mapped_column(String(100), nullable=False)
    snapshot_first_response_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    snapshot_resolution_minutes: Mapped[int] = mapped_column(Integer, nullable=False)

    first_response_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    first_responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    first_response_breached: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    resolution_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    resolution_breached: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    is_paused: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    paused_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    total_paused_seconds: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    ticket: Mapped["Ticket"] = relationship(back_populates="sla_tracking")
    policy: Mapped["SLAPolicy"] = relationship()
