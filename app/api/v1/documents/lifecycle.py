from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.v1.documents.dependencies import (
    get_job_service,
    get_repository,
    get_storage,
)
from app.api.v1.documents.serializers import to_ingestion_status
from app.auth import Principal, get_principal
from app.errors import AppError
from app.repositories.ingestion import IngestionRepository
from app.schemas import IngestionStatusResponse
from app.services.ingestion_jobs import IngestionJobService, QueueUnavailableError
from app.storage import ObjectStorage

logger = logging.getLogger("app.documents")


async def delete_document(
    document_id: UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    storage: Annotated[ObjectStorage, Depends(get_storage)],
) -> Response:
    result = await repository.delete_document_for_owner(document_id, principal.id)
    if result.status == "not_found":
        raise AppError(
            "not_found", "Document not found.", status_code=status.HTTP_404_NOT_FOUND
        )
    if result.status == "conflict":
        raise AppError(
            "ingestion_in_progress",
            "The document cannot be deleted while ingestion is in progress.",
            status_code=status.HTTP_409_CONFLICT,
        )
    if result.storage_key:
        try:
            await storage.delete(result.storage_key)
        except Exception:
            logger.error(
                "document_storage_cleanup_failed",
                extra={
                    "document_id": str(document_id),
                    "storage_key": result.storage_key,
                },
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def retry_ingestion(
    document_id: UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    job_service: Annotated[IngestionJobService, Depends(get_job_service)],
) -> IngestionStatusResponse:
    document = await repository.get_document_for_owner(document_id, principal.id)
    if document is None:
        raise AppError(
            "not_found", "Document not found.", status_code=status.HTTP_404_NOT_FOUND
        )
    job = await job_service.retry_document(document)
    try:
        await job_service.enqueue_job(job.id)
    except QueueUnavailableError:
        try:
            await repository.delete_job(job.id)
        except Exception:
            pass
        raise
    return to_ingestion_status(job)


def register(router: APIRouter) -> None:
    router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)(
        delete_document
    )
    router.post(
        "/{document_id}/ingestion/retry",
        response_model=IngestionStatusResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )(retry_ingestion)
