from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db import create_session_factory
from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.pipeline.types import ChunkDraft, PageContent
from app.repositories.ingestion import SqlAlchemyIngestionRepository
from app.services.ingestion_jobs import IngestionJobService, build_attempt_job
from app.settings import Settings

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


async def noop_enqueue(job_id: object) -> None:
    _ = job_id


def make_document() -> Document:
    return Document(
        id=uuid4(),
        owner_id="local-owner",
        filename="report.pdf",
        content_type="application/pdf",
        size_bytes=4,
        checksum_sha256="checksum",
        storage_backend="local",
        storage_key=f"documents/{uuid4()}/original.pdf",
        created_at=NOW,
        updated_at=NOW,
    )


def make_chunk(document_id, job_id, index: int = 0) -> Chunk:
    return Chunk(
        document_id=document_id,
        ingestion_job_id=job_id,
        chunk_index=index,
        text="chunk text",
        page_start=1,
        page_end=1,
        section_path=[],
        source_filename="report.pdf",
        ingestion_version="1",
        char_count=10,
        embedding=[0.1] * 1536,
        embedding_model="test-embed",
    )


def make_page(document_id, job_id) -> DocumentPage:
    return DocumentPage(
        document_id=document_id,
        ingestion_job_id=job_id,
        page_number=1,
        text="page text",
        extraction_method="text",
        headings=[],
        char_count=9,
    )


async def test_pgvector_round_trip_and_unique_chunk_constraint(
    clean_database: None,
    db_engine: AsyncEngine,
    integration_settings: Settings,
) -> None:
    _ = clean_database
    session_factory = create_session_factory(db_engine)
    document = make_document()
    job = build_attempt_job(document.id, 1, integration_settings, now=NOW)
    job.state = "processing"

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        await repository.add_document_with_job(document, job)
        embedding = [0.25] * 1536
        await repository.add_chunks(
            document.id,
            job.id,
            [
                ChunkDraft(
                    text="chunk text",
                    page_start=1,
                    page_end=1,
                    section_path=("Section",),
                )
            ],
            [embedding],
            source_filename=document.filename,
            ingestion_version=job.pipeline_version,
            embedding_model=integration_settings.embedding_model,
        )

    async with session_factory() as session:
        stored = await session.scalar(
            select(Chunk).where(Chunk.document_id == document.id)
        )
        assert stored is not None
        assert len(stored.embedding) == 1536
        assert stored.embedding[0] == pytest.approx(0.25)
        assert stored.section_path == ["Section"]
        assert stored.source_filename == "report.pdf"
        assert stored.ingestion_version == job.pipeline_version

        duplicate = make_chunk(document.id, job.id, index=0)
        session.add(duplicate)
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()


async def test_single_active_job_index_allows_new_attempt_after_terminal_state(
    clean_database: None,
    db_engine: AsyncEngine,
    integration_settings: Settings,
) -> None:
    _ = clean_database
    session_factory = create_session_factory(db_engine)
    document = make_document()
    first = build_attempt_job(document.id, 1, integration_settings, now=NOW)

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        await repository.add_document_with_job(document, first)

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        second = build_attempt_job(document.id, 2, integration_settings, now=NOW)
        with pytest.raises(IntegrityError):
            await repository.add_job(second)

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        interrupted = await repository.mark_interrupted(first.id, now=NOW)
        assert interrupted is not None
        assert interrupted.state == "failed"
        second = build_attempt_job(document.id, 2, integration_settings, now=NOW)
        await repository.add_job(second)

    async with session_factory() as session:
        active = await session.scalar(
            select(func.count())
            .select_from(IngestionJob)
            .where(
                IngestionJob.document_id == document.id,
                IngestionJob.state.in_(("queued", "processing")),
            )
        )
        assert active == 1


async def test_claim_heartbeat_and_stale_takeover(
    clean_database: None,
    db_engine: AsyncEngine,
    integration_settings: Settings,
) -> None:
    _ = clean_database
    session_factory = create_session_factory(db_engine)
    document = make_document()
    job = build_attempt_job(document.id, 1, integration_settings, now=NOW)
    now = [NOW]

    def now_fn() -> datetime:
        return now[0]

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        await repository.add_document_with_job(document, job)
        service = IngestionJobService(
            repository,
            integration_settings,
            noop_enqueue,
            now_fn=now_fn,
        )

        claimed = await service.claim_job(job.id)
        assert claimed is not None
        assert claimed.state == "processing"
        assert claimed.started_at == NOW

        now[0] = NOW + timedelta(seconds=10)
        assert await service.claim_job(job.id) is None

        now[0] = NOW + timedelta(seconds=20)
        assert await service.heartbeat(
            job.id,
            stage="extracting",
            pages_processed=1,
            pages_total=3,
        )
        heartbeat_time = now[0]

        now[0] = NOW + timedelta(seconds=30)
        assert await service.claim_job(job.id) is None

        now[0] = heartbeat_time + timedelta(
            seconds=integration_settings.ingestion_stale_seconds + 1
        )
        taken_over = await service.claim_job(job.id)
        assert taken_over is not None
        assert taken_over.state == "processing"
        assert taken_over.started_at == now[0]
        assert taken_over.stage == "extracting"
        assert taken_over.pages_processed == 1


async def test_retry_claim_clean_slate_keeps_only_latest_attempt(
    clean_database: None,
    db_engine: AsyncEngine,
    integration_settings: Settings,
) -> None:
    _ = clean_database
    session_factory = create_session_factory(db_engine)
    document = make_document()

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        service = IngestionJobService(
            repository,
            integration_settings,
            noop_enqueue,
            now_fn=lambda: NOW,
        )
        first = build_attempt_job(document.id, 1, integration_settings, now=NOW)
        await repository.add_document_with_job(document, first)

        claimed = await service.claim_job(first.id)
        assert claimed is not None
        await repository.add_pages(
            document.id,
            first.id,
            [
                PageContent(
                    page_number=1,
                    text="old page",
                    extraction_method="text",
                    headings=[],
                )
            ],
        )
        await repository.add_chunks(
            document.id,
            first.id,
            [
                ChunkDraft(
                    text="old chunk",
                    page_start=1,
                    page_end=1,
                    section_path=(),
                )
            ],
            [[0.2] * 1536],
            source_filename=document.filename,
            ingestion_version=first.pipeline_version,
            embedding_model=integration_settings.embedding_model,
        )
        finished = await service.finish_job(
            first.id,
            "partially_completed",
            pages_total=2,
            pages_processed=2,
            chunks_created=1,
            page_errors=[
                {
                    "page": 2,
                    "code": "ocr_unavailable",
                    "message": "OCR missing",
                }
            ],
        )
        assert finished is not None
        assert finished.state == "partially_completed"

        retry_job = await service.retry_document(document)
        assert retry_job.attempt == 2
        assert retry_job.state == "queued"

        claimed_retry = await service.claim_job(retry_job.id)
        assert claimed_retry is not None
        assert claimed_retry.state == "processing"

        page_count = await session.scalar(
            select(func.count())
            .select_from(DocumentPage)
            .where(DocumentPage.document_id == document.id)
        )
        chunk_count = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == document.id)
        )
        assert page_count == 0
        assert chunk_count == 0

        await repository.add_pages(
            document.id,
            retry_job.id,
            [
                PageContent(
                    page_number=1,
                    text="new page",
                    extraction_method="text",
                    headings=["Intro"],
                )
            ],
        )
        await repository.add_chunks(
            document.id,
            retry_job.id,
            [
                ChunkDraft(
                    text="new chunk",
                    page_start=1,
                    page_end=1,
                    section_path=("Intro",),
                )
            ],
            [[0.3] * 1536],
            source_filename=document.filename,
            ingestion_version=retry_job.pipeline_version,
            embedding_model=integration_settings.embedding_model,
        )
        completed = await service.finish_job(
            retry_job.id,
            "completed",
            pages_total=1,
            pages_processed=1,
            chunks_created=1,
        )
        assert completed is not None
        assert completed.state == "completed"

        chunks = list(
            await session.scalars(
                select(Chunk).where(Chunk.document_id == document.id)
            )
        )
        assert len(chunks) == 1
        assert chunks[0].text == "new chunk"
        assert chunks[0].ingestion_job_id == retry_job.id

        await service.finish_job(
            retry_job.id,
            "failed",
            error_code="embedding_provider_error",
        )
        # finish_job only transitions from processing; the completed job is terminal.
        chunks_after_completed = list(
            await session.scalars(
                select(Chunk).where(Chunk.document_id == document.id)
            )
        )
        assert chunks_after_completed == chunks


async def test_failed_finish_cleans_up_derived_rows(
    clean_database: None,
    db_engine: AsyncEngine,
    integration_settings: Settings,
) -> None:
    _ = clean_database
    session_factory = create_session_factory(db_engine)
    document = make_document()
    job = build_attempt_job(document.id, 1, integration_settings, now=NOW)

    async with session_factory() as session:
        repository = SqlAlchemyIngestionRepository(session)
        service = IngestionJobService(
            repository,
            integration_settings,
            noop_enqueue,
            now_fn=lambda: NOW,
        )
        await repository.add_document_with_job(document, job)
        claimed = await service.claim_job(job.id)
        assert claimed is not None
        await repository.add_pages(
            document.id,
            job.id,
            [
                PageContent(
                    page_number=1,
                    text="page text",
                    extraction_method="text",
                    headings=[],
                )
            ],
        )
        await repository.add_chunks(
            document.id,
            job.id,
            [
                ChunkDraft(
                    text="chunk text",
                    page_start=1,
                    page_end=1,
                    section_path=(),
                )
            ],
            [[0.5] * 1536],
            source_filename=document.filename,
            ingestion_version=job.pipeline_version,
            embedding_model=integration_settings.embedding_model,
        )
        failed = await service.finish_job(
            job.id,
            "failed",
            error_code="embedding_provider_error",
            error_message="Embedding provider failed after 4 attempts.",
        )
        assert failed is not None
        assert failed.state == "failed"

        page_count = await session.scalar(
            select(func.count())
            .select_from(DocumentPage)
            .where(DocumentPage.document_id == document.id)
        )
        chunk_count = await session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == document.id)
        )
        assert page_count == 0
        assert chunk_count == 0
