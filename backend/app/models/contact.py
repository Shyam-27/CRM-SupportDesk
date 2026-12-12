import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.company import Company
    from app.models.ticket import Ticket
    from app.models.user import User


class Contact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer contact belonging to a single company."""

    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_contacts_company_id_id"),
        UniqueConstraint("company_id", "email", name="uq_contacts_company_email"),
        Index("ix_contacts_company_id", "company_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    company: Mapped["Company"] = relationship(back_populates="contacts")
    user_account: Mapped["User | None"] = relationship(
        back_populates="contact",
        foreign_keys="User.contact_id",
        uselist=False,
    )
    tickets: Mapped[list["Ticket"]] = relationship(
        back_populates="contact",
        foreign_keys="Ticket.contact_id",
        overlaps="company,tickets",
    )
