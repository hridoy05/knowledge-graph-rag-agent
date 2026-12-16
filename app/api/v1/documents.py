from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import Principal, UploadPolicy, get_principal, get_upload_policy
from app.db import get_session
from app.errors import AppError
from app.jobs.dispatch import JobEnqueuer, get_enqueuer
from app.models import Document, IngestionJob
from app.repositories.ingestion import IngestionRepository, SqlAlchemyIngestionRepository
from app.schemas import (
    DocumentListResponse,
    DocumentResponse,
    DocumentSummaryResponse,
    IngestionStatusResponse,
    PageErrorResponse,
    UploadConfigResponse,
)
from app.services.ingestion_jobs import (
    IngestionJobService,
    QueueUnavailableError,
    build_attempt_job,
    utc_now,
)
from app.settings import Settings
from app.storage import ObjectStorage, StorageError, build_document_key

PDF_SIGNATURE = b"%PDF-"
READ_CHUNK_SIZE = 1024 * 1024
MULTIPART_OVERHEAD_SLACK = 64 * 1024

router = APIRouter(prefix="/documents", tags=["documents"])


def get_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IngestionRepository:
    return SqlAlchemyIngestionRepository(session)


def get_storage(request: Request) -> ObjectStorage:
    storage: ObjectStorage = request.app.state.storage
    return storage


def get_job_service(
    request: Request,
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    enqueuer: Annotated[JobEnqueuer, Depends(get_enqueuer)],
) -> IngestionJobService:
    return IngestionJobService(
        repository,
        request.app.state.settings,
        enqueuer,
    )


def _to_ingestion_status(job: IngestionJob) -> IngestionStatusResponse:
    return IngestionStatusResponse(
        state=job.state,
        stage=job.stage,
        pages_processed=job.pages_processed,
        pages_total=job.pages_total,
        chunks_created=job.chunks_created,
        attempt=job.attempt,
        pipeline_version=job.pipeline_version,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
        error_code=job.error_code,
        error_message=job.error_message,
        page_errors=[
            PageErrorResponse(
                page=int(item["page"]),
                code=str(item["code"]),
                message=str(item["message"]),
            )
            for item in (job.page_errors or [])
        ],
    )


def _to_document_response(document: Document, job: IngestionJob) -> DocumentResponse:
    return DocumentResponse(
        id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        checksum_sha256=document.checksum_sha256,
        created_at=document.created_at,
        updated_at=document.updated_at,
        ingestion=_to_ingestion_status(job),
    )


def _file_too_large(max_bytes: int) -> AppError:
    return AppError(
        "file_too_large",
        f"File exceeds the maximum upload size of {max_bytes} bytes.",
        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
    )


async def _read_capped(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise _file_too_large(max_bytes)
        chunks.append(chunk)
    return b"".join(chunks)


async def _parse_upload_form(request: Request, max_bytes: int) -> FormData:
    try:
        return await request.form(max_part_size=max_bytes + MULTIPART_OVERHEAD_SLACK)
    except StarletteHTTPException as exc:
        raise AppError(
            "validation_error", "Request validation failed", status_code=422
        ) from exc
    except Exception as exc:
        raise AppError(
            "validation_error", "Request validation failed", status_code=422
        ) from exc


async def _read_pdf_upload(request: Request, settings: Settings) -> tuple[str, str, bytes]:
    max_bytes = settings.upload_max_bytes
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length = int(content_length)
        except ValueError:
            length = 0
        if length > max_bytes + MULTIPART_OVERHEAD_SLACK:
            raise _file_too_large(max_bytes)

    form = await _parse_upload_form(request, max_bytes)
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise AppError(
                "validation_error", "A file is required.", status_code=422
            )
        raw_filename = upload.filename or ""
        filename = Path(raw_filename).name
        if not filename:
            raise AppError(
                "validation_error", "A file is required.", status_code=422
            )
        extension = Path(filename).suffix.lower()
        allowed_extensions = settings.upload_allowed_extension_list
        if extension not in allowed_extensions:
            raise AppError(
                "unsupported_file_type",
                "Unsupported file type. Allowed extensions: "
                + ", ".join(allowed_extensions),
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
        data = await _read_capped(upload, max_bytes)
        if not data.startswith(PDF_SIGNATURE):
            raise AppError(
                "unsupported_file_type",
                "File content is not a valid PDF.",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
        content_type = upload.content_type or "application/pdf"
        return filename, content_type, data
    finally:
        await form.close()


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    principal: Annotated[Principal, Depends(get_principal)],
    policy: Annotated[UploadPolicy, Depends(get_upload_policy)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    storage: Annotated[ObjectStorage, Depends(get_storage)],
    job_service: Annotated[IngestionJobService, Depends(get_job_service)],
) -> DocumentResponse:
    if not policy.can_upload(principal):
        raise AppError(
            "upload_forbidden",
            "You do not have permission to upload documents.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    settings: Settings = request.app.state.settings
    filename, content_type, data = await _read_pdf_upload(request, settings)
    now = utc_now()
    document_id = uuid4()
    storage_key = build_document_key(document_id)
    checksum = hashlib.sha256(data).hexdigest()

    try:
        await storage.put(storage_key, data, content_type=content_type)
    except StorageError as exc:
        raise AppError(
            "storage_unavailable",
            "Failed to store the uploaded file.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    document = Document(
        id=document_id,
        owner_id=principal.id,
        filename=filename,
        content_type=content_type,
        size_bytes=len(data),
        checksum_sha256=checksum,
        storage_backend=settings.storage_backend,
        storage_key=storage_key,
        created_at=now,
        updated_at=now,
    )
    job = build_attempt_job(document_id, 1, settings, now=now)

    try:
        await repository.add_document_with_job(document, job)
    except Exception:
        try:
            await storage.delete(storage_key)
        except Exception:
            pass
        raise

    try:
        await job_service.enqueue_job(job.id)
    except QueueUnavailableError:
        try:
            await repository.delete_document(document.id)
        except Exception:
            pass
        try:
            await storage.delete(storage_key)
        except Exception:
            pass
        raise

    return _to_document_response(document, job)


@router.get("/upload-config", response_model=UploadConfigResponse)
async def get_upload_config(request: Request) -> UploadConfigResponse:
    settings: Settings = request.app.state.settings
    return UploadConfigResponse(
        allowed_extensions=settings.upload_allowed_extension_list,
        allowed_content_types=settings.upload_allowed_content_type_list,
        max_bytes=settings.upload_max_bytes,
    )


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> DocumentListResponse:
    try:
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


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: UUID,
    principal: Annotated[Principal, Depends(get_principal)],
    repository: Annotated[IngestionRepository, Depends(get_repository)],
) -> DocumentResponse:
    document = await repository.get_document_for_owner(document_id, principal.id)
    if document is None:
        raise AppError(
            "not_found", "Document not found.", status_code=status.HTTP_404_NOT_FOUND
        )
    job = await repository.get_latest_job_for_document(document.id)
    if job is None:
        raise AppError(
            "not_found", "Document not found.", status_code=status.HTTP_404_NOT_FOUND
        )
    return _to_document_response(document, job)


@router.post(
    "/{document_id}/ingestion/retry",
    response_model=IngestionStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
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
    return _to_ingestion_status(job)
