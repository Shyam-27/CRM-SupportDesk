from sqlalchemy import Boolean, CheckConstraint, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import TicketPriority
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_type


class SLAPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable SLA target policy per ticket priority (24/7 calendar minutes)."""

    __tablename__ = "sla_policies"
    __table_args__ = (
        CheckConstraint(
            "first_response_minutes > 0",
            name="ck_sla_policy_first_response_positive",
        ),
        CheckConstraint(
            "resolution_minutes >= first_response_minutes",
            name="ck_sla_policy_resolution_ge_first_response",
        ),
    )

    priority: Mapped[TicketPriority] = mapped_column(
        enum_type(TicketPriority, "ticket_priority"),
        nullable=False,
        unique=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    first_response_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    resolution_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
