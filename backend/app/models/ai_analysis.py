import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import SentimentType
from app.models.mixins import UUIDPrimaryKeyMixin, enum_type, utc_now

if TYPE_CHECKING:
    from app.models.ticket import Ticket


class AIAnalysis(UUIDPrimaryKeyMixin, Base):
    """Advisory AI classification, priority, sentiment, and reply suggestion record."""

    __tablename__ = "ai_analyses"
    __table_args__ = (
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)",
            name="ck_ai_confidence_range",
        ),
        Index("ix_ai_analyses_ticket_created", "ticket_id", "created_at"),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    suggested_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    suggested_priority: Mapped[str | None] = mapped_column(String(30), nullable=True)
    sentiment: Mapped[SentimentType | None] = mapped_column(
        enum_type(SentimentType, "sentiment_type"),
        nullable=True,
    )
    is_urgent_flagged: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    suggested_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    provider_used: Mapped[str] = mapped_column(String(60), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    ticket: Mapped["Ticket"] = relationship(back_populates="ai_analyses")
