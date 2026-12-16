from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Protocol
from uuid import UUID

from celery import Celery, Task
from celery.exceptions import SoftTimeLimitExceeded

from app.db import create_engine, create_session_factory
from app.jobs.celery_app import create_celery_app
from app.jobs.dispatch import PROCESS_INGESTION_JOB_TASK
from app.models import IngestionJob
from app.pipeline.orchestrator import IngestionPipeline
from app.repositories.ingestion import SqlAlchemyIngestionRepository
from app.services.ingestion_jobs import IngestionJobService
from app.settings import Settings
from app.storage import create_storage


class PipelineLike(Protocol):
    async def run(self, job_id: UUID) -> IngestionJob | None: ...

    async def mark_timeout(self, job_id: UUID) -> IngestionJob | None: ...


PipelineFactory = Callable[[], PipelineLike]


async def _no_enqueue(job_id: UUID) -> None:
    _ = job_id


@asynccontextmanager
async def _pipeline_scope(
    settings: Settings,
    pipeline_factory: PipelineFactory | None,
) -> AsyncIterator[PipelineLike]:
    if pipeline_factory is not None:
        yield pipeline_factory()
        return

    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    storage = create_storage(settings)
    try:
        async with session_factory() as session:
            repository = SqlAlchemyIngestionRepository(session)
            job_service = IngestionJobService(repository, settings, _no_enqueue)
            pipeline = IngestionPipeline(
                repository=repository,
                storage=storage,
                job_service=job_service,
                settings=settings,
            )
            yield pipeline
    finally:
        await engine.dispose()


async def _run_pipeline(
    job_id: UUID,
    settings: Settings,
    pipeline_factory: PipelineFactory | None,
) -> IngestionJob | None:
    async with _pipeline_scope(settings, pipeline_factory) as pipeline:
        return await pipeline.run(job_id)


async def _mark_timeout(
    job_id: UUID,
    settings: Settings,
    pipeline_factory: PipelineFactory | None,
) -> IngestionJob | None:
    async with _pipeline_scope(settings, pipeline_factory) as pipeline:
        return await pipeline.mark_timeout(job_id)


def run_ingestion_job(
    job_id: str,
    *,
    settings: Settings,
    pipeline_factory: PipelineFactory | None = None,
) -> IngestionJob | None:
    parsed_job_id = UUID(job_id)
    try:
        return asyncio.run(
            _run_pipeline(parsed_job_id, settings, pipeline_factory)
        )
    except SoftTimeLimitExceeded:
        try:
            return asyncio.run(
                _mark_timeout(parsed_job_id, settings, pipeline_factory)
            )
        except Exception:
            logging.getLogger("app.ingestion").error(
                "ingestion_timeout_handler_failed",
                extra={
                    "job_id": job_id,
                    "error_code": "ingestion_timeout",
                },
            )
            return None


def build_process_ingestion_task(
    celery_app: Celery,
    settings: Settings,
    pipeline_factory: PipelineFactory | None = None,
) -> Task:
    @celery_app.task(
        name=PROCESS_INGESTION_JOB_TASK,
        soft_time_limit=settings.ingestion_timeout_seconds,
    )
    def process_ingestion_job(job_id: str) -> None:
        run_ingestion_job(
            job_id,
            settings=settings,
            pipeline_factory=pipeline_factory,
        )

    task = process_ingestion_job
    return task  # type: ignore[return-value]


def create_worker_task(
    settings: Settings,
    *,
    pipeline_factory: PipelineFactory | None = None,
) -> tuple[Celery, Task]:
    celery_app = create_celery_app(settings)
    task = build_process_ingestion_task(
        celery_app,
        settings,
        pipeline_factory=pipeline_factory,
    )
    return celery_app, task
