"""Upload body and the public document card. No bytes and no subject name."""

import uuid

from pydantic import BaseModel, ConfigDict

from app.models.document import Document


class UploadDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_type: str
    content_base64: str


class DocumentResponse(BaseModel):
    document_id: uuid.UUID
    media_type: str
    byte_size: int
    content_sha256: str
    subject_matched: bool


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]


def document_response(document: Document) -> DocumentResponse:
    return DocumentResponse(
        document_id=document.id,
        media_type=document.media_type,
        byte_size=document.byte_size,
        content_sha256=document.content_sha256,
        subject_matched=document.subject_matched,
    )
