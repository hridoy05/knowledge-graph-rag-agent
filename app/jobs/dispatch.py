from __future__ import annotations

import asyncio
from typing import Protocol
from uuid import UUID

from celery import Celery
from fastapi import Request

PROCESS_INGESTION_JOB_TASK = "app.jobs.tasks.process_ingestion_job"


class JobEnqueuer(Protocol):
    async def __call__(self, job_id: UUID) -> None: ...


def get_enqueuer(request: Request) -> JobEnqueuer:
    settings = request.app.state.settings
    celery_app = Celery("knowledge-graph-rag-agent", broker=settings.redis_url)

    async def enqueue(job_id: UUID) -> None:
        await asyncio.to_thread(
            celery_app.send_task,
            PROCESS_INGESTION_JOB_TASK,
            args=[str(job_id)],
        )

    return enqueue
