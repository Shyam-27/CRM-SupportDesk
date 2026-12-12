import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import TenantScope
from app.core.exceptions import AppException
from app.models.contact import Contact
from app.models.ticket import Ticket
from app.repositories import company_repository, contact_repository
from app.schemas.contact import ContactCreateRequest, ContactUpdateRequest


def list_contacts(
    db: Session,
    *,
    tenant: TenantScope,
    requested_company_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Contact], int]:
    effective_company_id = tenant.resolve_company_filter(requested_company_id)
    return contact_repository.list_contacts(
        db,
        company_id=effective_company_id,
        is_active=is_active,
        q=q,
        skip=skip,
        limit=limit,
    )


def get_contact(
    db: Session, *, contact_id: uuid.UUID, tenant: TenantScope
) -> Contact:
    contact = contact_repository.get_contact_by_id(
        db,
        contact_id,
        scoped_company_id=tenant.scoped_company_id,
    )
    if contact is None:
        raise AppException(
            code="CONTACT_NOT_FOUND",
            message="Contact not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return contact


def get_contact_ticket_history(
    db: Session, *, contact_id: uuid.UUID, tenant: TenantScope
) -> tuple[Contact, list[Ticket]]:
    contact = get_contact(db, contact_id=contact_id, tenant=tenant)
    tickets = contact_repository.list_contact_tickets(
        db,
        contact_id=contact.id,
        company_id=contact.company_id,
    )
    return contact, tickets


def create_contact(db: Session, payload: ContactCreateRequest) -> Contact:
    company = company_repository.get_company_by_id(db, payload.company_id)
    if company is None:
        raise AppException(
            code="COMPANY_NOT_FOUND",
            message="Target company not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    existing = contact_repository.get_contact_by_company_and_email(
        db, company_id=payload.company_id, email=payload.email
    )
    if existing is not None:
        raise AppException(
            code="CONTACT_ALREADY_EXISTS",
            message="A contact with this email already exists for this company.",
            status_code=status.HTTP_409_CONFLICT,
        )

    contact = Contact(
        company_id=payload.company_id,
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        job_title=payload.job_title,
        is_active=payload.is_active,
    )
    db.add(contact)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppException(
            code="CONTACT_ALREADY_EXISTS",
            message="A contact with this email already exists for this company.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    db.refresh(contact)
    return contact


def update_contact(
    db: Session, *, contact_id: uuid.UUID, payload: ContactUpdateRequest
) -> Contact:
    contact = contact_repository.get_contact_by_id(db, contact_id)
    if contact is None:
        raise AppException(
            code="CONTACT_NOT_FOUND",
            message="Contact not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    fields_set = payload.model_fields_set
    if "email" in fields_set and payload.email is not None:
        existing = contact_repository.get_contact_by_company_and_email(
            db, company_id=contact.company_id, email=payload.email
        )
        if existing is not None and existing.id != contact.id:
            raise AppException(
                code="CONTACT_ALREADY_EXISTS",
                message="A contact with this email already exists for this company.",
                status_code=status.HTTP_409_CONFLICT,
            )
        contact.email = payload.email

    if "full_name" in fields_set and payload.full_name is not None:
        contact.full_name = payload.full_name
    if "phone" in fields_set:
        contact.phone = payload.phone
    if "job_title" in fields_set:
        contact.job_title = payload.job_title
    if "is_active" in fields_set and payload.is_active is not None:
        contact.is_active = payload.is_active

    db.commit()
    db.refresh(contact)
    return contact
