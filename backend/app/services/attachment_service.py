import json
from pathlib import Path
import re
import uuid

from fastapi import UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import TenantScope
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.models.enums import TicketStatus
from app.models.ticket_attachment import TicketAttachment
from app.models.ticket_history import TicketHistory
from app.repositories import attachment_repository, ticket_repository

CHUNK_SIZE_BYTES = 64 * 1024  # 64 KB streaming read

EXECUTABLE_SIGNATURES: tuple[bytes, ...] = (
    b"MZ",  # PE / DOS / Windows EXE & DLL
    b"\x7fELF",  # Linux / Unix ELF binary
    b"\xfe\xed\xfa\xce",  # Mach-O 32-bit big-endian
    b"\xfe\xed\xfa\xcf",  # Mach-O 64-bit big-endian
    b"\xce\xfa\xed\xfe",  # Mach-O 32-bit little-endian
    b"\xcf\xfa\xed\xfe",  # Mach-O 64-bit little-endian
    b"\xca\xfe\xba\xbe",  # Mach-O Universal / Java class
)

ALLOWED_MIME_BY_EXTENSION: dict[str, set[str]] = {
    ".log": {"text/plain", "text/x-log"},
    ".txt": {"text/plain"},
    ".json": {"application/json", "text/json", "text/plain"},
    ".csv": {"text/csv", "application/csv", "text/plain"},
    ".pcap": {"application/vnd.tcpdump.pcap", "application/octet-stream"},
    ".pcapng": {"application/x-pcapng", "application/octet-stream"},
    ".zip": {"application/zip", "application/x-zip-compressed", "application/octet-stream"},
    ".tar": {"application/x-tar", "application/tar", "application/octet-stream"},
    ".gz": {"application/gzip", "application/x-gzip", "application/octet-stream"},
    ".tgz": {
        "application/gzip",
        "application/x-gzip",
        "application/x-compressed-tar",
        "application/octet-stream",
    },
}

CANONICAL_MIME_BY_EXTENSION: dict[str, str] = {
    ".log": "text/plain",
    ".txt": "text/plain",
    ".json": "application/json",
    ".csv": "text/csv",
    ".pcap": "application/vnd.tcpdump.pcap",
    ".pcapng": "application/x-pcapng",
    ".zip": "application/zip",
    ".tar": "application/x-tar",
    ".gz": "application/gzip",
    ".tgz": "application/gzip",
}

ZIP_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
GZIP_PREFIX = b"\x1f\x8b"
PCAP_PREFIXES = (
    b"\xd4\xc3\xb2\xa1",
    b"\xa1\xb2\xc3\xd4",
    b"\x4d\x3c\xb2\xa1",
    b"\xa1\xb2\x3c\x4d",
)
PCAPNG_PREFIX = b"\x0a\x0d\x0d\x0a"


def _validate_client_filename(raw_filename: str | None) -> tuple[str, str]:
    if not raw_filename or not raw_filename.strip():
        raise AppException(
            code="INVALID_FILENAME",
            message="Attachment filename is required.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    if "\x00" in raw_filename or ".." in raw_filename or "/" in raw_filename or "\\" in raw_filename:
        raise AppException(
            code="INVALID_FILENAME",
            message="Invalid filename characters or path traversal sequence detected.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    cleaned_name = re.sub(r"[\x00-\x1f\x7f]", "", raw_filename.strip())
    if not cleaned_name or len(cleaned_name) > 255:
        raise AppException(
            code="INVALID_FILENAME",
            message="Attachment filename is invalid or exceeds 255 characters.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    ext = Path(cleaned_name).suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXTENSION:
        raise AppException(
            code="UNSUPPORTED_ATTACHMENT_TYPE",
            message=f"File extension '{ext or 'none'}' is not permitted.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return cleaned_name, ext


def _validate_content_type(ext: str, raw_content_type: str | None) -> str:
    normalized_mime = (raw_content_type or "").split(";")[0].strip().lower()
    allowed = ALLOWED_MIME_BY_EXTENSION[ext]
    if normalized_mime not in allowed:
        raise AppException(
            code="INVALID_ATTACHMENT_MIME",
            message=f"Content-Type '{normalized_mime or 'missing'}' is not valid for '{ext}' files.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return CANONICAL_MIME_BY_EXTENSION[ext]


def _validate_text_payload(data: bytes, ext: str) -> None:
    if b"\x00" in data:
        raise AppException(
            code="INVALID_ATTACHMENT_SIGNATURE",
            message="Binary NUL bytes are not allowed in text-based attachments.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    try:
        decoded = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AppException(
            code="INVALID_ATTACHMENT_SIGNATURE",
            message=f"Attachment '{ext}' must be valid UTF-8 text.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc

    # Reject disallowed ASCII control characters (allow \t, \n, \r)
    for ch in decoded:
        code = ord(ch)
        if code < 32 and ch not in ("\t", "\n", "\r"):
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="Disallowed control characters detected in text attachment.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

    if ext == ".json":
        try:
            json.loads(decoded)
        except json.JSONDecodeError as exc:
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="JSON attachment does not contain valid JSON.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc


def _validate_magic_bytes(data: bytes, ext: str) -> None:
    for sig in EXECUTABLE_SIGNATURES:
        if data.startswith(sig):
            raise AppException(
                code="EXECUTABLE_ATTACHMENT_REJECTED",
                message="Executable binary signatures are strictly prohibited.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

    if ext in {".txt", ".log", ".csv", ".json"}:
        _validate_text_payload(data, ext)
        return

    if ext == ".zip":
        if not data.startswith(ZIP_PREFIXES):
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="File signature does not match a valid ZIP archive.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
    elif ext in {".gz", ".tgz"}:
        if not data.startswith(GZIP_PREFIX):
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="File signature does not match a valid GZIP archive.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
    elif ext == ".tar":
        if len(data) < 265 or data[257:262] != b"ustar":
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="File signature does not match a valid TAR archive.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
    elif ext == ".pcap":
        if not data.startswith(PCAP_PREFIXES):
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="File signature does not match a valid PCAP capture.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
    elif ext == ".pcapng":
        if not data.startswith(PCAPNG_PREFIX):
            raise AppException(
                code="INVALID_ATTACHMENT_SIGNATURE",
                message="File signature does not match a valid PCAPNG capture.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )


def safe_download_filename(original_filename: str) -> str:
    """Produce a safe ASCII filename for Content-Disposition headers."""
    cleaned = re.sub(r'[^A-Za-z0-9._-]', "_", original_filename)
    return cleaned[:150] or "attachment"


async def upload_attachment(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    upload: UploadFile,
    tenant: TenantScope,
) -> TicketAttachment:
    """Stream, validate, and safely store a ticket attachment."""
    ticket = ticket_repository.get_ticket_by_id(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if ticket.status == TicketStatus.CLOSED:
        raise AppException(
            code="TICKET_CLOSED",
            message="Cannot upload attachments to a closed ticket.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    cleaned_name, ext = _validate_client_filename(upload.filename)
    canonical_mime = _validate_content_type(ext, upload.content_type)

    settings = get_settings()
    max_bytes = settings.MAX_ATTACHMENT_SIZE_MB * 1024 * 1024

    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await upload.read(CHUNK_SIZE_BYTES)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            raise AppException(
                code="ATTACHMENT_TOO_LARGE",
                message=f"Attachment exceeds maximum allowed size of {settings.MAX_ATTACHMENT_SIZE_MB} MB.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        chunks.append(chunk)

    if total_size == 0:
        raise AppException(
            code="EMPTY_ATTACHMENT",
            message="Empty attachments are not allowed.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    payload_bytes = b"".join(chunks)
    _validate_magic_bytes(payload_bytes, ext)

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    upload_root.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    target_path = (upload_root / stored_filename).resolve()
    if not target_path.is_relative_to(upload_root):
        raise AppException(
            code="INVALID_STORAGE_PATH",
            message="Resolved attachment path escapes storage root.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    target_path.write_bytes(payload_bytes)
    try:
        attachment = TicketAttachment(
            ticket_id=ticket.id,
            uploaded_by_id=tenant.user.id,
            original_filename=cleaned_name,
            stored_filename=stored_filename,
            content_type=canonical_mime,
            file_size_bytes=total_size,
        )
        db.add(attachment)
        db.flush()

        db.add(
            TicketHistory(
                ticket_id=ticket.id,
                actor_id=tenant.user.id,
                event_type="attachment_uploaded",
                metadata_json={
                    "attachment_id": str(attachment.id),
                    "filename": cleaned_name,
                    "file_size_bytes": total_size,
                },
            )
        )
        db.commit()
        db.refresh(attachment)
        return attachment
    except Exception:
        db.rollback()
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise


def list_attachments(
    db: Session, *, ticket_id: uuid.UUID, tenant: TenantScope
) -> list[TicketAttachment]:
    ticket = ticket_repository.get_ticket_by_id(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return attachment_repository.list_ticket_attachments(db, ticket_id=ticket.id)


def get_attachment_for_download(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    attachment_id: uuid.UUID,
    tenant: TenantScope,
) -> tuple[TicketAttachment, Path]:
    ticket = ticket_repository.get_ticket_by_id(
        db, ticket_id, scoped_company_id=tenant.scoped_company_id
    )
    if ticket is None:
        raise AppException(
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    attachment = attachment_repository.get_ticket_attachment(
        db, ticket_id=ticket.id, attachment_id=attachment_id
    )
    if attachment is None:
        raise AppException(
            code="ATTACHMENT_NOT_FOUND",
            message="Attachment not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    upload_root = Path(get_settings().UPLOAD_DIR).resolve()
    file_path = (upload_root / attachment.stored_filename).resolve()
    if not file_path.is_relative_to(upload_root) or not file_path.is_file():
        raise AppException(
            code="ATTACHMENT_FILE_MISSING",
            message="Attachment file is unavailable.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    return attachment, file_path
