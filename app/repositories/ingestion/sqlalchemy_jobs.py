from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, DocumentPage, IngestionJob


class JobCommandsMixin:
    session: AsyncSession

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
