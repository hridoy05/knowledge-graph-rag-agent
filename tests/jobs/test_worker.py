from __future__ import annotations

from uuid import UUID, uuid4

from celery.exceptions import SoftTimeLimitExceeded

from app.jobs.tasks import create_worker_task
from app.models import IngestionJob
from tests.conftest import build_settings


class FakePipeline:
    def __init__(self, *, raise_timeout: bool = False) -> None:
        self.raise_timeout = raise_timeout
        self.runs: list[UUID] = []
        self.timeouts: list[UUID] = []

    async def run(self, job_id: UUID) -> IngestionJob | None:
        self.runs.append(job_id)
        if self.raise_timeout:
            raise SoftTimeLimitExceeded()
        return None

    async def mark_timeout(self, job_id: UUID) -> IngestionJob | None:
        self.timeouts.append(job_id)
        return None


def test_celery_app_uses_redis_broker_and_maps_soft_time_limit() -> None:
    settings = build_settings(
        redis_url="redis://redis.example:6380/2",
        ingestion_timeout_seconds=1234,
    )

    celery_app, task = create_worker_task(settings)

    assert celery_app.conf.broker_url == "redis://redis.example:6380/2"
    assert task.soft_time_limit == 1234


def test_worker_task_claim_exit_does_not_require_finish() -> None:
    job_id = uuid4()
    fake = FakePipeline()
    settings = build_settings()
    _, task = create_worker_task(settings, pipeline_factory=lambda: fake)

    task.run(str(job_id))

    assert fake.runs == [job_id]
    assert fake.timeouts == []


def test_worker_task_maps_soft_time_limit_to_ingestion_timeout() -> None:
    job_id = uuid4()
    fake = FakePipeline(raise_timeout=True)
    settings = build_settings()
    _, task = create_worker_task(settings, pipeline_factory=lambda: fake)

    task.run(str(job_id))

    assert fake.runs == [job_id]
    assert fake.timeouts == [job_id]
