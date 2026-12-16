from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: str
    version: str


class ReadinessResponse(BaseModel):
    status: str
    version: str
    dependencies: dict[str, str]


class PageErrorResponse(BaseModel):
    page: int
    code: str
    message: str


class IngestionStatusResponse(BaseModel):
    state: str
    stage: str | None
    pages_processed: int
    pages_total: int | None
    chunks_created: int
    attempt: int
    pipeline_version: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime
    error_code: str | None
    error_message: str | None
    page_errors: list[PageErrorResponse]


class DocumentSummaryResponse(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime
    ingestion_state: str


class DocumentListResponse(BaseModel):
    items: list[DocumentSummaryResponse]
    next_cursor: str | None


class DocumentResponse(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    checksum_sha256: str
    created_at: datetime
    updated_at: datetime
    ingestion: IngestionStatusResponse


class UploadConfigResponse(BaseModel):
    allowed_extensions: list[str]
    allowed_content_types: list[str]
    max_bytes: int
