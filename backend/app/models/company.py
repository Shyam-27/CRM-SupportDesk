from typing import TYPE_CHECKING

from sqlalchemy import Boolean, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.contact import Contact
    from app.models.ticket import Ticket
    from app.models.user import User


class Company(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer organization (tenant) in the multi-company CRM."""

    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    domain: Mapped[str | None] = mapped_column(String(150), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    plan_tier: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="standard",
        server_default=text("'standard'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    contacts: Mapped[list["Contact"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    users: Mapped[list["User"]] = relationship(back_populates="company")
    tickets: Mapped[list["Ticket"]] = relationship(back_populates="company")
