"""Document routes. The body cannot carry a subject name or a match flag."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.documents.schemas import (
    DocumentListResponse,
    DocumentResponse,
    UploadDocumentRequest,
    document_response,
)
from app.modules.documents.service import list_documents, upload_document

router = APIRouter()


@router.post(
    "/api/v1/journeys/{journey_id}/documents",
    response_model=DocumentResponse,
    status_code=201,
)
async def create_document(
    journey_id: uuid.UUID,
    body: UploadDocumentRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocumentResponse:
    document = await upload_document(
        session,
        user=user,
        journey_id=journey_id,
        media_type=body.media_type,
        content_base64=body.content_base64,
    )
    return document_response(document)


@router.get("/api/v1/journeys/{journey_id}/documents", response_model=DocumentListResponse)
async def read_documents(
    journey_id: uuid.UUID,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocumentListResponse:
    rows = await list_documents(session, user=user, journey_id=journey_id)
    return DocumentListResponse(documents=[document_response(row) for row in rows])
