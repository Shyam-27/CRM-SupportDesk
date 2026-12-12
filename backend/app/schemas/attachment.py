from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict


class AttachmentResponse(BaseModel):
    """Safe attachment metadata response (never exposes stored_filename or disk paths)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID
    comment_id: uuid.UUID | None
    uploaded_by_id: uuid.UUID
    original_filename: str
    content_type: str
    file_size_bytes: int
    created_at: datetime
