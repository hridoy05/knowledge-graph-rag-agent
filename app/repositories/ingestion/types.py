from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.pipeline.types import ChunkDraft, PageContent


@dataclass(frozen=True)
class DocumentWithJob:
    document: Document
    job: IngestionJob | None


DOCUMENT_SORTS = (
    "uploaded_desc",
    "uploaded_asc",
    "filename_asc",
    "filename_desc",
)
DEFAULT_DOCUMENT_SORT = "uploaded_desc"
ACTIVE_INGESTION_STATES = ("queued", "processing")


@dataclass(frozen=True)
class DocumentDeleteResult:
    status: str
    storage_key: str | None = None


class IngestionRepository(Protocol):
    async def add_document_with_job(self, document: Document, job: IngestionJob) -> None: ...

    async def delete_document(self, document_id: UUID) -> None: ...

    async def get_document(self, document_id: UUID) -> Document | None: ...

    async def get_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> Document | None: ...

    async def list_documents_for_owner(
        self,
        owner_id: str,
        limit: int,
        cursor: str | None,
        *,
        search: str | None = None,
        state: str | None = None,
        sort: str = DEFAULT_DOCUMENT_SORT,
    ) -> tuple[list[DocumentWithJob], str | None]: ...

    async def get_jobs_for_document(self, document_id: UUID) -> list[IngestionJob]: ...

    async def count_document_derived(self, document_id: UUID) -> tuple[int, int]: ...

    async def list_pages_for_document(
        self, document_id: UUID, limit: int, after: int | None
    ) -> tuple[list[DocumentPage], int | None]: ...

    async def list_chunks_for_document(
        self, document_id: UUID, limit: int, after: int | None
    ) -> tuple[list[Chunk], int | None]: ...

    async def delete_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> DocumentDeleteResult: ...

    async def get_job(self, job_id: UUID) -> IngestionJob | None: ...

    async def get_latest_job_for_document(self, document_id: UUID) -> IngestionJob | None: ...

    async def latest_attempt_number(self, document_id: UUID) -> int: ...

    async def add_job(self, job: IngestionJob) -> None: ...

    async def delete_job(self, job_id: UUID) -> None: ...

    async def claim_job(
        self, job_id: UUID, *, stale_before: datetime, now: datetime
    ) -> IngestionJob | None: ...

    async def heartbeat_job(
        self,
        job_id: UUID,
        *,
        now: datetime,
        stage: str | None = None,
        pages_processed: int | None = None,
        pages_total: int | None = None,
        chunks_created: int | None = None,
    ) -> bool: ...

    async def finish_job(
        self,
        job_id: UUID,
        *,
        state: str,
        now: datetime,
        pages_total: int | None = None,
        pages_processed: int | None = None,
        chunks_created: int | None = None,
        page_errors: list[dict[str, Any]] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> IngestionJob | None: ...

    async def mark_interrupted(self, job_id: UUID, *, now: datetime) -> IngestionJob | None: ...

    async def add_pages(
        self,
        document_id: UUID,
        ingestion_job_id: UUID,
        pages: Sequence[PageContent],
    ) -> None: ...

    async def add_chunks(
        self,
        document_id: UUID,
        ingestion_job_id: UUID,
        chunks: Sequence[ChunkDraft],
        embeddings: Sequence[Sequence[float]],
        *,
        source_filename: str,
        ingestion_version: str,
        embedding_model: str,
    ) -> None: ...
