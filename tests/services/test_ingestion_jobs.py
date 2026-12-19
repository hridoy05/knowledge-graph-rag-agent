from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.errors import AppError
from app.models import Document, IngestionJob
from app.services.ingestion_jobs import (
    PIPELINE_VERSION,
    IngestionJobService,
    QueueUnavailableError,
    build_attempt_job,
)
from tests.conftest import build_settings
from tests.fakes import FakeEnqueuer, FakeRepository

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_service(
    repository: FakeRepository,
    enqueuer: FakeEnqueuer | None = None,
    *,
    stale_seconds: int = 300,
) -> IngestionJobService:
    settings = build_settings(
        ingestion_stale_seconds=stale_seconds,
        chunk_max_chars=1500,
        chunk_overlap_chars=150,
        ocr_min_text_chars=40,
        embedding_model="test-embed",
    )
    return IngestionJobService(
        repository,
        settings,
        enqueuer or FakeEnqueuer(),
        now_fn=lambda: NOW,
    )


def make_document(owner: str = "local-owner") -> Document:
    return Document(
        id=uuid4(),
        owner_id=owner,
        filename="report.pdf",
        content_type="application/pdf",
        size_bytes=10,
        checksum_sha256="abc",
        storage_backend="local",
        storage_key="documents/x/original.pdf",
        created_at=NOW,
        updated_at=NOW,
    )


def add_job(
    repository: FakeRepository,
    document: Document,
    *,
    state: str = "queued",
    attempt: int = 1,
    updated_at: datetime = NOW,
) -> IngestionJob:
    job = build_attempt_job(document.id, attempt, build_settings(), now=updated_at)
    job.state = state
    job.updated_at = updated_at
    repository.jobs[job.id] = job
    return job


async def test_create_attempt_increments_attempt_and_snapshots_parameters() -> None:
    repository = FakeRepository()
    service = make_service(repository)
    document_id = uuid4()

    first = await service.create_attempt(document_id)
    second = await service.create_attempt(document_id)

    assert first.attempt == 1
    assert second.attempt == 2
    assert first.state == "queued"
    assert first.pipeline_version == PIPELINE_VERSION
    assert first.parameters == {
        "chunk_max_chars": 1500,
        "chunk_overlap_chars": 150,
        "ocr_min_text_chars": 40,
        "embedding_model": "test-embed",
    }
    assert first.created_at == NOW
    assert first.updated_at == NOW
    assert repository.jobs[first.id] is first
    assert repository.jobs[second.id] is second


async def test_enqueue_helper_calls_enqueuer_and_maps_failure() -> None:
    repository = FakeRepository()
    enqueuer = FakeEnqueuer()
    service = make_service(repository, enqueuer)
    job_id = uuid4()

    await service.enqueue_job(job_id)
    assert enqueuer.calls == [job_id]

    failing = make_service(repository, FakeEnqueuer(should_fail=True))
    with pytest.raises(QueueUnavailableError) as excinfo:
        await failing.enqueue_job(job_id)
    assert excinfo.value.code == "queue_unavailable"
    assert excinfo.value.status_code == 503


async def test_claim_moves_queued_job_to_processing_and_clears_derived_rows() -> None:
    repository = FakeRepository()
    document = make_document()
    job = add_job(repository, document, state="queued")
    repository.derived[document.id] = 3
    service = make_service(repository)

    claimed = await service.claim_job(job.id)

    assert claimed is job
    assert job.state == "processing"
    assert job.started_at == NOW
    assert job.updated_at == NOW
    assert repository.derived[document.id] == 0


async def test_claim_takes_over_stale_processing_job() -> None:
    repository = FakeRepository()
    document = make_document()
    stale = NOW - timedelta(seconds=301)
    job = add_job(repository, document, state="processing", updated_at=stale)
    job.started_at = stale
    job.page_errors = [{"page": 1, "code": "ocr_unavailable", "message": "old"}]
    repository.derived[document.id] = 2
    service = make_service(repository)

    claimed = await service.claim_job(job.id)

    assert claimed is job
    assert job.state == "processing"
    assert job.started_at == NOW
    assert job.updated_at == NOW
    assert job.page_errors == []
    assert repository.derived[document.id] == 0


async def test_claim_exits_for_fresh_processing_job_on_redelivery() -> None:
    repository = FakeRepository()
    document = make_document()
    fresh = NOW - timedelta(seconds=299)
    job = add_job(repository, document, state="processing", updated_at=fresh)
    job.started_at = fresh
    repository.derived[document.id] = 2
    service = make_service(repository)

    claimed = await service.claim_job(job.id)

    assert claimed is None
    assert job.state == "processing"
    assert job.started_at == fresh
    assert job.updated_at == fresh
    assert repository.derived[document.id] == 2


async def test_claim_exits_for_terminal_job() -> None:
    repository = FakeRepository()
    document = make_document()
    job = add_job(repository, document, state="failed")
    service = make_service(repository)

    assert await service.claim_job(job.id) is None
    assert job.state == "failed"


async def test_heartbeat_updates_progress_only_while_processing() -> None:
    repository = FakeRepository()
    document = make_document()
    job = add_job(repository, document, state="processing", updated_at=NOW - timedelta(seconds=5))
    service = make_service(repository)

    updated = await service.heartbeat(
        job.id,
        stage="embedding",
        pages_processed=2,
        pages_total=3,
        chunks_created=4,
    )

    assert updated is True
    assert job.stage == "embedding"
    assert job.pages_processed == 2
    assert job.pages_total == 3
    assert job.chunks_created == 4
    assert job.updated_at == NOW

    queued_job = add_job(repository, make_document(), state="queued")
    assert await service.heartbeat(queued_job.id, stage="extracting") is False
    assert queued_job.stage is None


async def test_finish_completed_preserves_derived_rows() -> None:
    repository = FakeRepository()
    document = make_document()
    job = add_job(repository, document, state="processing")
    repository.derived[document.id] = 2
    service = make_service(repository)

    finished = await service.finish_job(
        job.id,
        "completed",
        pages_total=3,
        pages_processed=3,
        chunks_created=2,
    )

    assert finished is job
    assert job.state == "completed"
    assert job.finished_at == NOW
    assert job.updated_at == NOW
    assert job.pages_processed == 3
    assert job.chunks_created == 2
    assert job.error_code is None
    assert repository.derived[document.id] == 2


async def test_finish_partially_completed_preserves_page_errors() -> None:
    repository = FakeRepository()
    document = make_document()
    job = add_job(repository, document, state="processing")
    repository.derived[document.id] = 1
    service = make_service(repository)
    errors = [{"page": 2, "code": "ocr_unavailable", "message": "OCR unavailable"}]

    finished = await service.finish_job(
        job.id,
        "partially_completed",
        pages_total=2,
        pages_processed=2,
        chunks_created=1,
        page_errors=errors,
        error_code="ocr_unavailable",
        error_message="One page failed",
    )

    assert finished is job
    assert job.state == "partially_completed"
    assert job.page_errors == errors
    assert job.error_code == "ocr_unavailable"
    assert repository.derived[document.id] == 1


async def test_finish_failed_deletes_derived_rows_and_records_error() -> None:
    repository = FakeRepository()
    document = make_document()
    job = add_job(repository, document, state="processing")
    repository.derived[document.id] = 4
    service = make_service(repository)

    finished = await service.finish_job(
        job.id,
        "failed",
        error_code="pdf_invalid",
        error_message="The PDF could not be read.",
    )

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "pdf_invalid"
    assert job.error_message == "The PDF could not be read."
    assert repository.derived[document.id] == 0


async def test_finish_rejects_invalid_state() -> None:
    repository = FakeRepository()
    service = make_service(repository)

    with pytest.raises(ValueError):
        await service.finish_job(uuid4(), "queued")


async def test_retry_failed_job_creates_next_attempt() -> None:
    repository = FakeRepository()
    document = make_document()
    old = add_job(repository, document, state="failed", attempt=1)
    service = make_service(repository)

    new = await service.retry_document(document)

    assert new.id != old.id
    assert new.attempt == 2
    assert new.state == "queued"
    assert old.state == "failed"
    assert repository.jobs[new.id] is new
    assert await repository.latest_attempt_number(document.id) == 2


async def test_retry_partially_completed_creates_next_attempt() -> None:
    repository = FakeRepository()
    document = make_document()
    old = add_job(repository, document, state="partially_completed", attempt=2)
    service = make_service(repository)

    new = await service.retry_document(document)

    assert new.attempt == 3
    assert new.state == "queued"
    assert old.state == "partially_completed"


@pytest.mark.parametrize("state", ["queued", "processing"])
async def test_retry_stale_active_job_marks_interrupted_and_creates_next(
    state: str,
) -> None:
    repository = FakeRepository()
    document = make_document()
    stale = NOW - timedelta(seconds=301)
    old = add_job(repository, document, state=state, attempt=2, updated_at=stale)
    repository.derived[document.id] = 1
    service = make_service(repository)

    new = await service.retry_document(document)

    assert old.state == "failed"
    assert old.error_code == "ingestion_interrupted"
    assert old.finished_at == NOW
    assert repository.derived[document.id] == 0
    assert new.attempt == 3
    assert new.state == "queued"


@pytest.mark.parametrize("state", ["queued", "processing"])
async def test_retry_rejects_fresh_active_job(state: str) -> None:
    repository = FakeRepository()
    document = make_document()
    old = add_job(
        repository,
        document,
        state=state,
        attempt=1,
        updated_at=NOW - timedelta(seconds=10),
    )
    service = make_service(repository)
    before = dict(repository.jobs)

    with pytest.raises(AppError) as excinfo:
        await service.retry_document(document)

    assert excinfo.value.code == "ingestion_in_progress"
    assert excinfo.value.status_code == 409
    assert repository.jobs == before
    assert old.state == state
    assert old.error_code is None


async def test_retry_rejects_completed_document() -> None:
    repository = FakeRepository()
    document = make_document()
    old = add_job(repository, document, state="completed", attempt=1)
    repository.derived[document.id] = 2
    service = make_service(repository)

    with pytest.raises(AppError) as excinfo:
        await service.retry_document(document)

    assert excinfo.value.code == "ingestion_completed"
    assert excinfo.value.status_code == 409
    assert len(repository.jobs) == 1
    assert old.state == "completed"
    assert repository.derived[document.id] == 2


async def test_retry_without_previous_job_starts_at_attempt_one() -> None:
    repository = FakeRepository()
    document = make_document()
    service = make_service(repository)

    new = await service.retry_document(document)

    assert new.attempt == 1
    assert new.state == "queued"
