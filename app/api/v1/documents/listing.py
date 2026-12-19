from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.documents.dependencies import get_repository
from app.api.v1.documents.serializers import (
    to_chunk_response,
    to_ingestion_status,
    to_page_response,
)
from app.auth import Principal, get_principal
from app.errors import AppError
from app.models import INGESTION_STATES, Document
from app.repositories.ingestion import (
    DEFAULT_DOCUMENT_SORT,
    DOCUMENT_SORTS,
    IngestionRepository,
    decode_after_cursor,
    encode_after_cursor,
)
from app.schemas import (
    ChunkListResponse,
    DocumentCountsResponse,
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentPageListResponse,
    DocumentSummaryResponse,
)


def _get_owned_document(
    document: Document | None,
) -> Document:
    if document is None:
        raise AppError(
            "not_found", "Document not found.", status_code=status.HTTP_404_NOT_FOUND
        )
    return document


def _decode_cursor_or_error(cursor: str | None) -> int | None:
    if cursor is None:
        return None
    try:
        return decode_after_cursor(cursor)
    except ValueError as exc:
        raise AppError(
            "validation_error", "Invalid pagination cursor.", status_code=422
        ) from exc


async def list_documents(
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
    q: str | None = None,
    state: str | None = None,
    sort: str = DEFAULT_DOCUMENT_SORT,
) -> DocumentListResponse:
    search: str | None = None
    if q is not None:
        trimmed = q.strip()
        if trimmed:
            if len(trimmed) > 200:
                raise AppError(
                    "validation_error",
                    "Search query must be 200 characters or fewer.",
                    status_code=422,
                )
            search = trimmed
    if state is not None and state not in INGESTION_STATES:
        raise AppError(
            "validation_error", "Unsupported ingestion state.", status_code=422
        )
    if sort not in DOCUMENT_SORTS:
        raise AppError("validation_error", "Unsupported sort option.", status_code=422)
    keywords: dict[str, str] = {}
    if search is not None:
        keywords["search"] = search
    if state is not None:
        keywords["state"] = state
    if sort != DEFAULT_DOCUMENT_SORT:
        keywords["sort"] = sort
    try:
        if keywords:
            items, next_cursor = await repository.list_documents_for_owner(
                principal.id, limit, cursor, **keywords
            )
        else:
            items, next_cursor = await repository.list_documents_for_owner(
                principal.id, limit, cursor
            )
    except ValueError as exc:
        raise AppError(
            "validation_error", "Invalid pagination cursor.", status_code=422
        ) from exc
    return DocumentListResponse(
        items=[
            DocumentSummaryResponse(
                id=item.document.id,
                filename=item.document.filename,
                content_type=item.document.content_type,
                size_bytes=item.document.size_bytes,
                created_at=item.document.created_at,
                ingestion_state=item.job.state if item.job is not None else "failed",
            )
            for item in items
        ],
        next_cursor=next_cursor,
    )


async def get_document(
    document_id: UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
) -> DocumentDetailResponse:
    document = _get_owned_document(
        await repository.get_document_for_owner(document_id, principal.id)
    )
    job = await repository.get_latest_job_for_document(document.id)
    if job is None:
        raise AppError(
            "not_found", "Document not found.", status_code=status.HTTP_404_NOT_FOUND
        )
    history = await repository.get_jobs_for_document(document.id)
    page_count, chunk_count = await repository.count_document_derived(document.id)
    return DocumentDetailResponse(
        id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        checksum_sha256=document.checksum_sha256,
        created_at=document.created_at,
        updated_at=document.updated_at,
        ingestion=to_ingestion_status(job),
        history=[to_ingestion_status(item) for item in history],
        counts=DocumentCountsResponse(pages=page_count, chunks=chunk_count),
    )


async def list_document_pages(
    document_id: UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> DocumentPageListResponse:
    document = _get_owned_document(
        await repository.get_document_for_owner(document_id, principal.id)
    )
    after = _decode_cursor_or_error(cursor)
    pages, next_after = await repository.list_pages_for_document(
        document.id, limit, after
    )
    return DocumentPageListResponse(
        items=[to_page_response(page) for page in pages],
        next_cursor=encode_after_cursor(next_after) if next_after is not None else None,
    )


async def list_document_chunks(
    document_id: UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> ChunkListResponse:
    document = _get_owned_document(
        await repository.get_document_for_owner(document_id, principal.id)
    )
    after = _decode_cursor_or_error(cursor)
    chunks, next_after = await repository.list_chunks_for_document(
        document.id, limit, after
    )
    return ChunkListResponse(
        items=[to_chunk_response(chunk) for chunk in chunks],
        next_cursor=encode_after_cursor(next_after) if next_after is not None else None,
    )


def register(router: APIRouter) -> None:
    router.get("", response_model=DocumentListResponse)(list_documents)
    router.get("/{document_id}", response_model=DocumentDetailResponse)(get_document)
    router.get("/{document_id}/pages", response_model=DocumentPageListResponse)(
        list_document_pages
    )
    router.get("/{document_id}/chunks", response_model=ChunkListResponse)(
        list_document_chunks
    )
