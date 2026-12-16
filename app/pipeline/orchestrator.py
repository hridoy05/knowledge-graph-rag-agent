from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded

from app.models import IngestionJob
from app.pipeline.chunking import chunk_pages
from app.pipeline.embeddings import EmbeddingClient, build_embedding_client
from app.pipeline.events import IngestionEventLogger
from app.pipeline.extraction import extract_pages
from app.pipeline.types import (
    ChunkDraft,
    ExtractionResult,
    PageContent,
    PipelineError,
)
from app.repositories.ingestion import IngestionRepository
from app.services.ingestion_jobs import IngestionJobService
from app.settings import Settings
from app.storage.base import ObjectStorage, StorageError

Extractor = Callable[..., Awaitable[ExtractionResult]]
Chunker = Callable[..., list[ChunkDraft]]


@dataclass(frozen=True)
class PipelineParameters:
    chunk_max_chars: int
    chunk_overlap_chars: int
    ocr_min_text_chars: int
    embedding_model: str

    @classmethod
    def from_job(cls, job: IngestionJob, settings: Settings) -> PipelineParameters:
        snapshot = job.parameters or {}

        def _int(name: str, fallback: int) -> int:
            value = snapshot.get(name, fallback)
            return int(value) if isinstance(value, (int, float, str)) else fallback

        model = snapshot.get("embedding_model", settings.embedding_model)
        return cls(
            chunk_max_chars=_int("chunk_max_chars", settings.chunk_max_chars),
            chunk_overlap_chars=_int(
                "chunk_overlap_chars", settings.chunk_overlap_chars
            ),
            ocr_min_text_chars=_int("ocr_min_text_chars", settings.ocr_min_text_chars),
            embedding_model=str(model),
        )


def _failure_details(
    page_errors: Sequence[dict[str, Any]],
) -> tuple[str, str]:
    if page_errors:
        codes = {str(item.get("code", "")) for item in page_errors}
        if len(codes) == 1:
            code = next(iter(codes))
        else:
            code = "no_text_extracted"
        message = (
            str(page_errors[0].get("message", ""))
            if len(codes) == 1
            else "No text could be extracted from the document."
        )
        return code, message
    return "no_text_extracted", "No text could be extracted from the document."


class IngestionPipeline:
    def __init__(
        self,
        *,
        repository: IngestionRepository,
        storage: ObjectStorage,
        job_service: IngestionJobService,
        settings: Settings,
        embedding_client: EmbeddingClient | None = None,
        extractor: Extractor = extract_pages,
        chunker: Chunker = chunk_pages,
        events: IngestionEventLogger | None = None,
    ) -> None:
        self.repository = repository
        self.storage = storage
        self.job_service = job_service
        self.settings = settings
        self.embedding_client = embedding_client
        self.extractor = extractor
        self.chunker = chunker
        self.events = events or IngestionEventLogger()

    async def _heartbeat(
        self,
        job_id: UUID,
        *,
        stage: str | None = None,
        pages_processed: int | None = None,
        pages_total: int | None = None,
        chunks_created: int | None = None,
    ) -> None:
        await self.job_service.heartbeat(
            job_id,
            stage=stage,
            pages_processed=pages_processed,
            pages_total=pages_total,
            chunks_created=chunks_created,
        )

    async def _finish_failed(
        self,
        job: IngestionJob,
        *,
        error_code: str,
        error_message: str,
        pages_total: int | None,
        pages_processed: int | None,
        page_errors: list[dict[str, Any]],
        started: float,
    ) -> IngestionJob | None:
        finished = await self.job_service.finish_job(
            job.id,
            "failed",
            pages_total=pages_total,
            pages_processed=pages_processed,
            chunks_created=0,
            page_errors=page_errors,
            error_code=error_code,
            error_message=error_message,
        )
        self.events.finished(
            finished or job,
            state="failed",
            duration_ms=round((perf_counter() - started) * 1000, 2),
            pages_total=pages_total,
            pages_processed=pages_processed,
            chunks_created=0,
            error_code=error_code,
        )
        return finished

    async def run(self, job_id: UUID) -> IngestionJob | None:
        started = perf_counter()
        job = await self.job_service.claim_job(job_id)
        if job is None:
            self.events.claim_exited(job_id)
            return None

        events = self.events
        events.started(job)
        document = await self.repository.get_document(job.document_id)
        parameters = PipelineParameters.from_job(job, self.settings)
        pages_total: int | None = None
        pages_processed: int | None = 0
        page_errors: list[dict[str, Any]] = []
        chunks_created = 0
        current_stage: str | None = None
        stage_started = started
        pages: list[PageContent] = []

        try:
            if document is None:
                raise PipelineError(
                    "storage_unavailable",
                    "The stored document record could not be found.",
                )

            current_stage = "extracting"
            stage_started = perf_counter()
            await self._heartbeat(job.id, stage=current_stage, pages_processed=0)
            events.stage_started(job, current_stage)
            try:
                pdf_bytes = await self.storage.get(document.storage_key)
            except StorageError as exc:
                raise PipelineError(
                    "storage_unavailable",
                    "The stored original file could not be read.",
                ) from exc

            async def page_heartbeat(processed: int, total: int) -> None:
                nonlocal pages_processed, pages_total
                pages_processed = processed
                pages_total = total
                await self._heartbeat(
                    job.id,
                    pages_processed=processed,
                    pages_total=total,
                )

            extraction = await self.extractor(
                pdf_bytes,
                ocr_min_text_chars=parameters.ocr_min_text_chars,
                heartbeat=page_heartbeat,
            )
            pages = list(extraction.pages)
            pages_total = extraction.pages_total
            pages_processed = extraction.pages_total
            page_errors = [dict(item) for item in extraction.page_errors]
            await self._heartbeat(
                job.id,
                pages_processed=pages_processed,
                pages_total=pages_total,
            )
            await self.repository.add_pages(document.id, job.id, pages)
            events.stage_completed(
                job,
                "extracting",
                duration_ms=round((perf_counter() - stage_started) * 1000, 2),
                pages_total=pages_total,
                pages_processed=pages_processed,
            )

            if not pages:
                code, message = _failure_details(page_errors)
                return await self._finish_failed(
                    job,
                    error_code=code,
                    error_message=message,
                    pages_total=pages_total,
                    pages_processed=pages_processed,
                    page_errors=page_errors,
                    started=started,
                )

            current_stage = "chunking"
            stage_started = perf_counter()
            await self._heartbeat(
                job.id,
                stage=current_stage,
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=0,
            )
            events.stage_started(job, current_stage)
            chunks = self.chunker(
                pages,
                max_chars=parameters.chunk_max_chars,
                overlap_chars=parameters.chunk_overlap_chars,
            )
            events.stage_completed(
                job,
                "chunking",
                duration_ms=round((perf_counter() - stage_started) * 1000, 2),
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=len(chunks),
            )
            if not chunks:
                return await self._finish_failed(
                    job,
                    error_code="no_text_extracted",
                    error_message="No text could be extracted from the document.",
                    pages_total=pages_total,
                    pages_processed=pages_processed,
                    page_errors=page_errors,
                    started=started,
                )

            current_stage = "embedding"
            stage_started = perf_counter()
            await self._heartbeat(
                job.id,
                stage=current_stage,
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=0,
            )
            events.stage_started(job, current_stage)
            embedding_client = self.embedding_client or build_embedding_client(
                api_key=self.settings.openai_api_key,
                model=parameters.embedding_model,
                batch_size=self.settings.embedding_batch_size,
                max_retries=self.settings.embedding_max_retries,
            )
            embeddings = await embedding_client.embed([chunk.text for chunk in chunks])
            if len(embeddings) != len(chunks):
                raise PipelineError(
                    "embedding_provider_error",
                    "Embedding provider returned an unexpected number of embeddings.",
                )
            await self.repository.add_chunks(
                document.id,
                job.id,
                chunks,
                embeddings,
                source_filename=document.filename,
                ingestion_version=job.pipeline_version,
                embedding_model=parameters.embedding_model,
            )
            chunks_created = len(chunks)
            await self._heartbeat(
                job.id,
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=chunks_created,
            )
            events.stage_completed(
                job,
                "embedding",
                duration_ms=round((perf_counter() - stage_started) * 1000, 2),
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=chunks_created,
            )

            current_stage = None
            code = None
            message = None
            if page_errors:
                state = "partially_completed"
                codes = {str(item.get("code", "")) for item in page_errors}
                code = next(iter(codes)) if len(codes) == 1 else "partial_extraction"
                message = f"{len(page_errors)} page(s) could not be extracted."
            else:
                state = "completed"
            finished = await self.job_service.finish_job(
                job.id,
                state,
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=chunks_created,
                page_errors=page_errors,
                error_code=code,
                error_message=message,
            )
            events.finished(
                finished or job,
                state=state,
                duration_ms=round((perf_counter() - started) * 1000, 2),
                pages_total=pages_total,
                pages_processed=pages_processed,
                chunks_created=chunks_created,
                error_code=code,
            )
            return finished
        except SoftTimeLimitExceeded:
            raise
        except PipelineError as exc:
            events.error(
                job,
                stage=current_stage,
                error_code=exc.code,
                duration_ms=round((perf_counter() - started) * 1000, 2),
            )
            return await self._finish_failed(
                job,
                error_code=exc.code,
                error_message=exc.message,
                pages_total=pages_total,
                pages_processed=pages_processed,
                page_errors=page_errors,
                started=started,
            )
        except Exception:
            events.error(
                job,
                stage=current_stage,
                error_code="internal_error",
                duration_ms=round((perf_counter() - started) * 1000, 2),
            )
            return await self._finish_failed(
                job,
                error_code="internal_error",
                error_message="An unexpected error occurred during ingestion.",
                pages_total=pages_total,
                pages_processed=pages_processed,
                page_errors=page_errors,
                started=started,
            )

    async def mark_timeout(self, job_id: UUID) -> IngestionJob | None:
        job = await self.repository.get_job(job_id)
        if job is None:
            return None
        self.events.error(
            job,
            stage=job.stage,
            error_code="ingestion_timeout",
            duration_ms=0.0,
        )
        finished = await self.job_service.finish_job(
            job_id,
            "failed",
            error_code="ingestion_timeout",
            error_message="Ingestion timed out before it finished.",
        )
        if finished is not None:
            self.events.finished(
                finished,
                state="failed",
                duration_ms=0.0,
                pages_total=finished.pages_total,
                pages_processed=finished.pages_processed,
                chunks_created=finished.chunks_created,
                error_code="ingestion_timeout",
            )
        return finished
