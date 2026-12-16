from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.pipeline.types import ChunkDraft, PageContent


@dataclass(frozen=True)
class DocumentWithJob:
    document: Document
    job: IngestionJob | None


def encode_cursor(created_at: datetime, document_id: UUID) -> str:
    payload = json.dumps(
        {"created_at": created_at.isoformat(), "id": str(document_id)},
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
        created_at = datetime.fromisoformat(payload["created_at"])
        document_id = UUID(payload["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid pagination cursor") from exc
    if created_at.tzinfo is None:
        raise ValueError("Invalid pagination cursor")
    return created_at, document_id


class IngestionRepository(Protocol):
    async def add_document_with_job(self, document: Document, job: IngestionJob) -> None: ...

    async def delete_document(self, document_id: UUID) -> None: ...

    async def get_document(self, document_id: UUID) -> Document | None: ...

    async def get_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> Document | None: ...

    async def list_documents_for_owner(
        self, owner_id: str, limit: int, cursor: str | None
    ) -> tuple[list[DocumentWithJob], str | None]: ...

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


class SqlAlchemyIngestionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_document_with_job(self, document: Document, job: IngestionJob) -> None:
        try:
            self.session.add_all([document, job])
            await self.session.flush()
            await self.session.refresh(document)
            await self.session.refresh(job)
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def delete_document(self, document_id: UUID) -> None:
        try:
            await self.session.execute(delete(Document).where(Document.id == document_id))
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def get_document(self, document_id: UUID) -> Document | None:
        result = await self.session.execute(
            select(Document).where(Document.id == document_id)
        )
        return result.scalar_one_or_none()

    async def get_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> Document | None:
        result = await self.session.execute(
            select(Document).where(
                Document.id == document_id,
                Document.owner_id == owner_id,
            )
        )
        return result.scalar_one_or_none()

    async def _latest_jobs_for_documents(
        self, document_ids: list[UUID]
    ) -> dict[UUID, IngestionJob]:
        if not document_ids:
            return {}
        result = await self.session.execute(
            select(IngestionJob)
            .where(IngestionJob.document_id.in_(document_ids))
            .order_by(IngestionJob.document_id, IngestionJob.attempt.desc())
        )
        latest: dict[UUID, IngestionJob] = {}
        for job in result.scalars():
            latest.setdefault(job.document_id, job)
        return latest

    async def list_documents_for_owner(
        self, owner_id: str, limit: int, cursor: str | None
    ) -> tuple[list[DocumentWithJob], str | None]:
        statement = select(Document).where(Document.owner_id == owner_id)
        if cursor is not None:
            cursor_created_at, cursor_id = decode_cursor(cursor)
            statement = statement.where(
                or_(
                    Document.created_at < cursor_created_at,
                    and_(
                        Document.created_at == cursor_created_at,
                        Document.id < cursor_id,
                    ),
                )
            )
        statement = (
            statement.order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit + 1)
        )
        result = await self.session.execute(statement)
        documents = list(result.scalars())
        has_more = len(documents) > limit
        documents = documents[:limit]
        jobs = await self._latest_jobs_for_documents([document.id for document in documents])
        items = [
            DocumentWithJob(document=document, job=jobs.get(document.id))
            for document in documents
        ]
        next_cursor = (
            encode_cursor(documents[-1].created_at, documents[-1].id)
            if has_more and documents
            else None
        )
        return items, next_cursor

    async def get_job(self, job_id: UUID) -> IngestionJob | None:
        result = await self.session.execute(
            select(IngestionJob).where(IngestionJob.id == job_id)
        )
        return result.scalar_one_or_none()

    async def get_latest_job_for_document(self, document_id: UUID) -> IngestionJob | None:
        result = await self.session.execute(
            select(IngestionJob)
            .where(IngestionJob.document_id == document_id)
            .order_by(IngestionJob.attempt.desc(), IngestionJob.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def latest_attempt_number(self, document_id: UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.max(IngestionJob.attempt), 0)).where(
                IngestionJob.document_id == document_id
            )
        )
        return int(result.scalar_one())

    async def add_job(self, job: IngestionJob) -> None:
        try:
            self.session.add(job)
            await self.session.flush()
            await self.session.refresh(job)
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def delete_job(self, job_id: UUID) -> None:
        try:
            await self.session.execute(delete(IngestionJob).where(IngestionJob.id == job_id))
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def claim_job(
        self, job_id: UUID, *, stale_before: datetime, now: datetime
    ) -> IngestionJob | None:
        statement = (
            update(IngestionJob)
            .where(
                IngestionJob.id == job_id,
                or_(
                    IngestionJob.state == "queued",
                    and_(
                        IngestionJob.state == "processing",
                        IngestionJob.updated_at < stale_before,
                    ),
                ),
            )
            .values(
                state="processing",
                started_at=now,
                finished_at=None,
                updated_at=now,
                page_errors=[],
                error_code=None,
                error_message=None,
            )
            .returning(IngestionJob)
            .execution_options(synchronize_session=False)
        )
        try:
            result = await self.session.execute(statement)
            job = result.scalar_one_or_none()
            if job is None:
                await self.session.rollback()
                return None
            await self.session.execute(
                delete(Chunk).where(Chunk.document_id == job.document_id)
            )
            await self.session.execute(
                delete(DocumentPage).where(DocumentPage.document_id == job.document_id)
            )
            await self.session.commit()
            return job
        except Exception:
            await self.session.rollback()
            raise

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
        values: dict[str, Any] = {"updated_at": now}
        if stage is not None:
            values["stage"] = stage
        if pages_processed is not None:
            values["pages_processed"] = pages_processed
        if pages_total is not None:
            values["pages_total"] = pages_total
        if chunks_created is not None:
            values["chunks_created"] = chunks_created
        try:
            result = await self.session.execute(
                update(IngestionJob)
                .where(IngestionJob.id == job_id, IngestionJob.state == "processing")
                .values(**values)
                .returning(IngestionJob.id)
                .execution_options(synchronize_session=False)
            )
            updated = result.scalar_one_or_none() is not None
            await self.session.commit()
            return updated
        except Exception:
            await self.session.rollback()
            raise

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
        values: dict[str, Any] = {
            "state": state,
            "stage": None,
            "finished_at": now,
            "updated_at": now,
            "error_code": error_code,
            "error_message": error_message,
            "page_errors": page_errors if page_errors is not None else [],
        }
        if pages_total is not None:
            values["pages_total"] = pages_total
        if pages_processed is not None:
            values["pages_processed"] = pages_processed
        if chunks_created is not None:
            values["chunks_created"] = chunks_created
        try:
            result = await self.session.execute(
                update(IngestionJob)
                .where(IngestionJob.id == job_id, IngestionJob.state == "processing")
                .values(**values)
                .returning(IngestionJob)
                .execution_options(synchronize_session=False)
            )
            job = result.scalar_one_or_none()
            if job is None:
                await self.session.rollback()
                return None
            if state == "failed":
                await self.session.execute(
                    delete(Chunk).where(Chunk.document_id == job.document_id)
                )
                await self.session.execute(
                    delete(DocumentPage).where(DocumentPage.document_id == job.document_id)
                )
            await self.session.commit()
            return job
        except Exception:
            await self.session.rollback()
            raise

    async def add_pages(
        self,
        document_id: UUID,
        ingestion_job_id: UUID,
        pages: Sequence[PageContent],
    ) -> None:
        if not pages:
            return
        rows = [
            DocumentPage(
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
        try:
            self.session.add_all(rows)
            await self.session.flush()
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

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
        if not chunks:
            return
        rows = [
            Chunk(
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
        try:
            self.session.add_all(rows)
            await self.session.flush()
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def mark_interrupted(self, job_id: UUID, *, now: datetime) -> IngestionJob | None:
        try:
            result = await self.session.execute(
                update(IngestionJob)
                .where(
                    IngestionJob.id == job_id,
                    IngestionJob.state.in_(("queued", "processing")),
                )
                .values(
                    state="failed",
                    stage=None,
                    finished_at=now,
                    updated_at=now,
                    page_errors=[],
                    error_code="ingestion_interrupted",
                    error_message="Ingestion was interrupted before it finished.",
                )
                .returning(IngestionJob)
                .execution_options(synchronize_session=False)
            )
            job = result.scalar_one_or_none()
            if job is None:
                await self.session.rollback()
                return None
            await self.session.execute(
                delete(Chunk).where(Chunk.document_id == job.document_id)
            )
            await self.session.execute(
                delete(DocumentPage).where(DocumentPage.document_id == job.document_id)
            )
            await self.session.commit()
            return job
        except Exception:
            await self.session.rollback()
            raise
