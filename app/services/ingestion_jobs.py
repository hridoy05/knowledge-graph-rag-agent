from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.errors import AppError
from app.jobs.dispatch import JobEnqueuer
from app.models import Document, IngestionJob
from app.repositories.ingestion import IngestionRepository
from app.settings import Settings

PIPELINE_VERSION = "1"
TERMINAL_STATES = frozenset({"completed", "partially_completed", "failed"})


class QueueUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "queue_unavailable",
            "Ingestion queue is unavailable. Please try again.",
            status_code=503,
        )


def utc_now() -> datetime:
    return datetime.now(UTC)


def build_parameters_snapshot(settings: Settings) -> dict[str, Any]:
    return {
        "chunk_max_chars": settings.chunk_max_chars,
        "chunk_overlap_chars": settings.chunk_overlap_chars,
        "ocr_min_text_chars": settings.ocr_min_text_chars,
        "embedding_model": settings.embedding_model,
    }


def build_attempt_job(
    document_id: UUID,
    attempt: int,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> IngestionJob:
    timestamp = now or utc_now()
    return IngestionJob(
        id=uuid4(),
        document_id=document_id,
        attempt=attempt,
        state="queued",
        stage=None,
        pipeline_version=PIPELINE_VERSION,
        parameters=build_parameters_snapshot(settings),
        pages_total=None,
        pages_processed=0,
        chunks_created=0,
        page_errors=[],
        error_code=None,
        error_message=None,
        created_at=timestamp,
        started_at=None,
        finished_at=None,
        updated_at=timestamp,
    )


class IngestionJobService:
    def __init__(
        self,
        repository: IngestionRepository,
        settings: Settings,
        enqueuer: JobEnqueuer,
        *,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.enqueuer = enqueuer
        self._now = now_fn

    async def create_attempt(self, document_id: UUID) -> IngestionJob:
        attempt = await self.repository.latest_attempt_number(document_id) + 1
        job = build_attempt_job(document_id, attempt, self.settings, now=self._now())
        await self.repository.add_job(job)
        return job

    async def enqueue_job(self, job_id: UUID) -> None:
        try:
            await self.enqueuer(job_id)
        except Exception as exc:
            raise QueueUnavailableError() from exc

    async def claim_job(self, job_id: UUID) -> IngestionJob | None:
        now = self._now()
        stale_before = now - timedelta(seconds=self.settings.ingestion_stale_seconds)
        return await self.repository.claim_job(job_id, stale_before=stale_before, now=now)

    async def heartbeat(
        self,
        job_id: UUID,
        *,
        stage: str | None = None,
        pages_processed: int | None = None,
        pages_total: int | None = None,
        chunks_created: int | None = None,
    ) -> bool:
        return await self.repository.heartbeat_job(
            job_id,
            now=self._now(),
            stage=stage,
            pages_processed=pages_processed,
            pages_total=pages_total,
            chunks_created=chunks_created,
        )

    async def finish_job(
        self,
        job_id: UUID,
        state: str,
        *,
        pages_total: int | None = None,
        pages_processed: int | None = None,
        chunks_created: int | None = None,
        page_errors: list[dict[str, Any]] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> IngestionJob | None:
        if state not in TERMINAL_STATES:
            raise ValueError(f"Invalid terminal ingestion state: {state}")
        return await self.repository.finish_job(
            job_id,
            state=state,
            now=self._now(),
            pages_total=pages_total,
            pages_processed=pages_processed,
            chunks_created=chunks_created,
            page_errors=page_errors,
            error_code=error_code,
            error_message=error_message,
        )

    async def retry_document(self, document: Document) -> IngestionJob:
        now = self._now()
        stale_before = now - timedelta(seconds=self.settings.ingestion_stale_seconds)
        latest = await self.repository.get_latest_job_for_document(document.id)
        if latest is None:
            next_attempt = 1
        elif latest.state in ("queued", "processing"):
            if latest.updated_at >= stale_before:
                raise AppError(
                    "ingestion_in_progress",
                    "An ingestion is already in progress for this document.",
                    status_code=409,
                )
            interrupted = await self.repository.mark_interrupted(latest.id, now=now)
            if interrupted is None:
                raise AppError(
                    "ingestion_in_progress",
                    "An ingestion is already in progress for this document.",
                    status_code=409,
                )
            next_attempt = latest.attempt + 1
        elif latest.state == "completed":
            raise AppError(
                "ingestion_completed",
                "Completed ingestions cannot be retried.",
                status_code=409,
            )
        else:
            next_attempt = latest.attempt + 1
        job = build_attempt_job(document.id, next_attempt, self.settings, now=now)
        await self.repository.add_job(job)
        return job
