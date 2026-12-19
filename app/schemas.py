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


class DocumentCountsResponse(BaseModel):
    pages: int
    chunks: int


class DocumentDetailResponse(DocumentResponse):
    history: list[IngestionStatusResponse]
    counts: DocumentCountsResponse


class DocumentPageResponse(BaseModel):
    page_number: int
    text: str
    extraction_method: str
    headings: list[str]
    char_count: int


class DocumentPageListResponse(BaseModel):
    items: list[DocumentPageResponse]
    next_cursor: str | None


class ChunkResponse(BaseModel):
    id: UUID
    chunk_index: int
    text: str
    page_start: int
    page_end: int
    section_path: list[str]
    source_filename: str
    ingestion_version: str
    char_count: int


class ChunkListResponse(BaseModel):
    items: list[ChunkResponse]
    next_cursor: str | None


class UploadConfigResponse(BaseModel):
    allowed_extensions: list[str]
    allowed_content_types: list[str]
    max_bytes: int
