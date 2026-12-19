from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.pipeline.types import ChunkDraft, PageContent
from app.repositories.ingestion import (
    DEFAULT_DOCUMENT_SORT,
    DocumentDeleteResult,
    DocumentWithJob,
    decode_cursor,
    encode_cursor,
)
from app.storage.base import StorageObjectNotFound


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.put_calls: list[str] = []
        self.delete_calls: list[str] = []

    async def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self.put_calls.append(key)
        self.objects[key] = data

    async def get(self, key: str) -> bytes:
        if key not in self.objects:
            raise StorageObjectNotFound(key)
        return self.objects[key]

    async def delete(self, key: str) -> None:
        self.delete_calls.append(key)
        self.objects.pop(key, None)

    async def exists(self, key: str) -> bool:
        return key in self.objects


class FakeRepository:
    def __init__(self) -> None:
        self.documents: dict[UUID, Document] = {}
        self.jobs: dict[UUID, IngestionJob] = {}
        self.derived: dict[UUID, int] = {}
        self.pages: dict[UUID, list[DocumentPage]] = {}
        self.chunks: dict[UUID, list[Chunk]] = {}
        self.added_jobs: list[UUID] = []
        self.deleted_documents: list[UUID] = []
        self.deleted_jobs: list[UUID] = []

    async def add_document_with_job(self, document: Document, job: IngestionJob) -> None:
        self.documents[document.id] = document
        self.jobs[job.id] = job

    async def delete_document(self, document_id: UUID) -> None:
        self.deleted_documents.append(document_id)
        self.documents.pop(document_id, None)
        for job_id in [jid for jid, job in self.jobs.items() if job.document_id == document_id]:
            self.jobs.pop(job_id, None)
        self.derived.pop(document_id, None)
        self.pages.pop(document_id, None)
        self.chunks.pop(document_id, None)

    async def get_document(self, document_id: UUID) -> Document | None:
        return self.documents.get(document_id)

    async def get_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> Document | None:
        document = self.documents.get(document_id)
        if document is None or document.owner_id != owner_id:
            return None
        return document

    async def list_documents_for_owner(
        self,
        owner_id: str,
        limit: int,
        cursor: str | None,
        *,
        search: str | None = None,
        state: str | None = None,
        sort: str = DEFAULT_DOCUMENT_SORT,
    ) -> tuple[list[DocumentWithJob], str | None]:
        documents = [
            document
            for document in self.documents.values()
            if document.owner_id == owner_id
        ]
        if search:
            needle = search.casefold()
            documents = [doc for doc in documents if needle in doc.filename.casefold()]
        if state is not None:
            filtered: list[Document] = []
            for document in documents:
                job = await self.get_latest_job_for_document(document.id)
                latest_state = job.state if job is not None else "failed"
                if latest_state == state:
                    filtered.append(document)
            documents = filtered
        descending = sort.endswith("_desc")
        if sort.startswith("uploaded_"):
            key_fn = lambda doc: (doc.created_at, doc.id)  # noqa: E731
        else:
            key_fn = lambda doc: (doc.filename.lower(), doc.id)  # noqa: E731
        documents.sort(key=key_fn, reverse=descending)
        if cursor is not None:
            _, cursor_value, cursor_id = decode_cursor(cursor, expected_sort=sort)
            if sort.startswith("uploaded_"):
                from datetime import datetime

                cursor_key: object = datetime.fromisoformat(cursor_value)
            else:
                cursor_key = cursor_value
            if descending:
                documents = [
                    doc
                    for doc in documents
                    if key_fn(doc) < (cursor_key, cursor_id)
                ]
            else:
                documents = [
                    doc
                    for doc in documents
                    if key_fn(doc) > (cursor_key, cursor_id)
                ]
        page = documents[: limit + 1]
        has_more = len(page) > limit
        page = page[:limit]
        items = [
            DocumentWithJob(
                document=document,
                job=await self.get_latest_job_for_document(document.id),
            )
            for document in page
        ]
        if has_more and page:
            last = page[-1]
            cursor_value = (
                last.created_at.isoformat()
                if sort.startswith("uploaded_")
                else last.filename.lower()
            )
            next_cursor = encode_cursor(sort, cursor_value, last.id)
        else:
            next_cursor = None
        return items, next_cursor

    async def get_jobs_for_document(self, document_id: UUID) -> list[IngestionJob]:
        jobs = [job for job in self.jobs.values() if job.document_id == document_id]
        return sorted(jobs, key=lambda job: (job.attempt, job.created_at))

    async def count_document_derived(self, document_id: UUID) -> tuple[int, int]:
        return (
            len(self.pages.get(document_id, [])),
            len(self.chunks.get(document_id, [])),
        )

    async def list_pages_for_document(
        self, document_id: UUID, limit: int, after: int | None
    ) -> tuple[list[DocumentPage], int | None]:
        pages = sorted(
            self.pages.get(document_id, []), key=lambda page: page.page_number
        )
        if after is not None:
            pages = [page for page in pages if page.page_number > after]
        has_more = len(pages) > limit
        pages = pages[:limit]
        next_after = pages[-1].page_number if has_more and pages else None
        return pages, next_after

    async def list_chunks_for_document(
        self, document_id: UUID, limit: int, after: int | None
    ) -> tuple[list[Chunk], int | None]:
        chunks = sorted(
            self.chunks.get(document_id, []), key=lambda chunk: chunk.chunk_index
        )
        if after is not None:
            chunks = [chunk for chunk in chunks if chunk.chunk_index > after]
        has_more = len(chunks) > limit
        chunks = chunks[:limit]
        next_after = chunks[-1].chunk_index if has_more and chunks else None
        return chunks, next_after

    async def delete_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> DocumentDeleteResult:
        document = self.documents.get(document_id)
        if document is None or document.owner_id != owner_id:
            return DocumentDeleteResult("not_found")
        latest = await self.get_latest_job_for_document(document_id)
        if latest is not None and latest.state in ("queued", "processing"):
            return DocumentDeleteResult("conflict")
        storage_key = document.storage_key
        await self.delete_document(document_id)
        return DocumentDeleteResult("deleted", storage_key)

    async def get_job(self, job_id: UUID) -> IngestionJob | None:
        return self.jobs.get(job_id)

    async def get_latest_job_for_document(self, document_id: UUID) -> IngestionJob | None:
        jobs = [job for job in self.jobs.values() if job.document_id == document_id]
        if not jobs:
            return None
        return max(jobs, key=lambda job: (job.attempt, job.created_at))

    async def latest_attempt_number(self, document_id: UUID) -> int:
        attempts = [
            job.attempt for job in self.jobs.values() if job.document_id == document_id
        ]
        return max(attempts, default=0)

    async def add_job(self, job: IngestionJob) -> None:
        self.jobs[job.id] = job
        self.added_jobs.append(job.id)

    async def delete_job(self, job_id: UUID) -> None:
        self.deleted_jobs.append(job_id)
        self.jobs.pop(job_id, None)

    async def claim_job(
        self, job_id: UUID, *, stale_before: datetime, now: datetime
    ) -> IngestionJob | None:
        job = self.jobs.get(job_id)
        if job is None:
            return None
        eligible = job.state == "queued" or (
            job.state == "processing" and job.updated_at < stale_before
        )
        if not eligible:
            return None
        job.state = "processing"
        job.started_at = now
        job.finished_at = None
        job.updated_at = now
        job.page_errors = []
        job.error_code = None
        job.error_message = None
        self.derived[job.document_id] = 0
        self.pages[job.document_id] = []
        self.chunks[job.document_id] = []
        return job

    async def heartbeat_job(
        self,
        job_id: UUID,
        *,
        now: datetime,
        stage: str | None = None,
        pages_processed: int | None = None,
        pages_total: int | None = None,
        chunks_created: int | None = None,
    ) -> bool:
        job = self.jobs.get(job_id)
        if job is None or job.state != "processing":
            return False
        job.updated_at = now
        if stage is not None:
            job.stage = stage
        if pages_processed is not None:
            job.pages_processed = pages_processed
        if pages_total is not None:
            job.pages_total = pages_total
        if chunks_created is not None:
            job.chunks_created = chunks_created
        return True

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
    ) -> IngestionJob | None:
        job = self.jobs.get(job_id)
        if job is None or job.state != "processing":
            return None
        job.state = state
        job.stage = None
        job.finished_at = now
        job.updated_at = now
        job.error_code = error_code
        job.error_message = error_message
        job.page_errors = page_errors if page_errors is not None else []
        if pages_total is not None:
            job.pages_total = pages_total
        if pages_processed is not None:
            job.pages_processed = pages_processed
        if chunks_created is not None:
            job.chunks_created = chunks_created
        if state == "failed":
            self.derived[job.document_id] = 0
            self.pages[job.document_id] = []
            self.chunks[job.document_id] = []
        return job

    async def mark_interrupted(self, job_id: UUID, *, now: datetime) -> IngestionJob | None:
        job = self.jobs.get(job_id)
        if job is None or job.state not in ("queued", "processing"):
            return None
        job.state = "failed"
        job.stage = None
        job.finished_at = now
        job.updated_at = now
        job.page_errors = []
        job.error_code = "ingestion_interrupted"
        job.error_message = "Ingestion was interrupted before it finished."
        self.derived[job.document_id] = 0
        self.pages[job.document_id] = []
        self.chunks[job.document_id] = []
        return job

    async def add_pages(
        self,
        document_id: UUID,
        ingestion_job_id: UUID,
        pages: Sequence[PageContent],
    ) -> None:
        self.pages[document_id] = [
            DocumentPage(
                id=uuid4(),
                document_id=document_id,
                ingestion_job_id=ingestion_job_id,
                page_number=page.page_number,
                text=page.text,
                extraction_method=page.extraction_method,
                headings=list(page.headings),
                char_count=page.char_count,
            )
            for page in pages
        ]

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
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Every chunk must have exactly one embedding")
        self.chunks[document_id] = [
            Chunk(
                id=uuid4(),
                document_id=document_id,
                ingestion_job_id=ingestion_job_id,
                chunk_index=index,
                text=chunk.text,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                section_path=list(chunk.section_path),
                source_filename=source_filename,
                ingestion_version=ingestion_version,
                char_count=chunk.char_count,
                embedding=list(embedding),
                embedding_model=embedding_model,
            )
            for index, (chunk, embedding) in enumerate(
                zip(chunks, embeddings, strict=True)
            )
        ]
        self.derived[document_id] = len(self.chunks[document_id])


class FakeEnqueuer:
    def __init__(self, should_fail: bool = False) -> None:
        self.calls: list[UUID] = []
        self.should_fail = should_fail

    async def __call__(self, job_id: UUID) -> None:
        self.calls.append(job_id)
        if self.should_fail:
            raise RuntimeError("broker publish failed")


class FakeEmbeddingClient:
    def __init__(
        self,
        *,
        dimension: int = 1536,
        should_fail: Exception | None = None,
    ) -> None:
        self.dimension = dimension
        self.should_fail = should_fail
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.should_fail is not None:
            raise self.should_fail
        return [[0.1] * self.dimension for _ in texts]
