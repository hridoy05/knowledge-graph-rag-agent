from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.logging import JsonFormatter
from app.models import Document, IngestionJob
from app.pipeline.orchestrator import IngestionPipeline
from app.pipeline.types import (
    ChunkDraft,
    ExtractionResult,
    PageContent,
    PipelineError,
)
from app.services.ingestion_jobs import IngestionJobService, build_attempt_job
from app.settings import Settings
from tests.conftest import build_settings
from tests.fakes import (
    FakeEmbeddingClient,
    FakeEnqueuer,
    FakeRepository,
    FakeStorage,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class RecordingRepository(FakeRepository):
    def __init__(self) -> None:
        super().__init__()
        self.heartbeats: list[dict[str, Any]] = []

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
        self.heartbeats.append(
            {
                "job_id": job_id,
                "stage": stage,
                "pages_processed": pages_processed,
                "pages_total": pages_total,
                "chunks_created": chunks_created,
            }
        )
        return await super().heartbeat_job(
            job_id,
            now=now,
            stage=stage,
            pages_processed=pages_processed,
            pages_total=pages_total,
            chunks_created=chunks_created,
        )


PageHeartbeat = Callable[[int, int], Awaitable[None]]


class FakeExtractor:
    def __init__(
        self,
        result: ExtractionResult | None = None,
        *,
        error: Exception | None = None,
        emit_heartbeats: bool = True,
    ) -> None:
        self.result = result
        self.error = error
        self.emit_heartbeats = emit_heartbeats
        self.calls: list[dict[str, Any]] = []

    async def __call__(
        self,
        pdf_bytes: bytes,
        *,
        ocr_min_text_chars: int,
        heartbeat: PageHeartbeat | None = None,
    ) -> ExtractionResult:
        self.calls.append(
            {"pdf_bytes": pdf_bytes, "ocr_min_text_chars": ocr_min_text_chars}
        )
        if self.error is not None:
            raise self.error
        if (
            self.emit_heartbeats
            and heartbeat is not None
            and self.result is not None
        ):
            for processed in range(1, self.result.pages_total + 1):
                await heartbeat(processed, self.result.pages_total)
        assert self.result is not None
        return self.result


class FakeChunker:
    def __init__(self, chunks: list[ChunkDraft]) -> None:
        self.chunks = chunks
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        pages: list[PageContent],
        *,
        max_chars: int,
        overlap_chars: int,
    ) -> list[ChunkDraft]:
        self.calls.append(
            {
                "pages": pages,
                "max_chars": max_chars,
                "overlap_chars": overlap_chars,
            }
        )
        return list(self.chunks)


def make_document(filename: str = "report.pdf") -> Document:
    return Document(
        id=uuid4(),
        owner_id="local-owner",
        filename=filename,
        content_type="application/pdf",
        size_bytes=4,
        checksum_sha256="checksum",
        storage_backend="local",
        storage_key=f"documents/{uuid4()}/original.pdf",
        created_at=NOW,
        updated_at=NOW,
    )


def make_pipeline(
    *,
    settings: Settings | None = None,
    snapshot_settings: Settings | None = None,
    extractor: FakeExtractor | None = None,
    chunker: FakeChunker | None = None,
    embedder: FakeEmbeddingClient | None = None,
) -> tuple[RecordingRepository, FakeStorage, IngestionPipeline, Document, IngestionJob]:
    repository = RecordingRepository()
    storage = FakeStorage()
    settings = settings or build_settings(
        chunk_max_chars=200,
        chunk_overlap_chars=20,
        embedding_model="test-embed",
        openai_api_key="super-secret-key",
    )
    document = make_document()
    job = build_attempt_job(
        document.id,
        1,
        snapshot_settings or settings,
        now=NOW,
    )
    repository.documents[document.id] = document
    repository.jobs[job.id] = job
    storage.objects[document.storage_key] = b"%PDF-1.7\nfixture"
    job_service = IngestionJobService(repository, settings, FakeEnqueuer())
    kwargs: dict[str, Any] = {
        "repository": repository,
        "storage": storage,
        "job_service": job_service,
        "settings": settings,
        "embedding_client": embedder or FakeEmbeddingClient(),
    }
    if extractor is not None:
        kwargs["extractor"] = extractor
    if chunker is not None:
        kwargs["chunker"] = chunker
    pipeline = IngestionPipeline(**kwargs)
    return repository, storage, pipeline, document, job


def completed_extraction() -> ExtractionResult:
    return ExtractionResult(
        pages=[
            PageContent(
                page_number=1,
                text="Introduction\nThe body text is here.",
                extraction_method="text",
                headings=["Introduction"],
            )
        ],
        page_errors=[],
        pages_total=1,
    )


async def test_pipeline_completes_and_persists_pages_chunks_and_provenance(
    caplog: Any,
) -> None:
    caplog.set_level(logging.INFO, logger="app.ingestion")
    extractor = FakeExtractor(completed_extraction())
    repository, storage, pipeline, document, job = make_pipeline(extractor=extractor)

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "completed"
    assert job.stage is None
    assert job.pages_total == 1
    assert job.pages_processed == 1
    assert job.chunks_created == 1
    assert job.error_code is None
    assert job.page_errors == []
    assert extractor.calls[0]["pdf_bytes"] == b"%PDF-1.7\nfixture"
    assert extractor.calls[0]["ocr_min_text_chars"] == 50

    pages = repository.pages[document.id]
    assert len(pages) == 1
    assert pages[0].page_number == 1
    assert pages[0].text == "Introduction\nThe body text is here."
    assert pages[0].extraction_method == "text"
    assert pages[0].headings == ["Introduction"]
    assert pages[0].char_count == len(pages[0].text)

    chunks = repository.chunks[document.id]
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.document_id == document.id
    assert chunk.ingestion_job_id == job.id
    assert chunk.chunk_index == 0
    assert chunk.page_start == 1
    assert chunk.page_end == 1
    assert chunk.section_path == ["Introduction"]
    assert chunk.source_filename == "report.pdf"
    assert chunk.ingestion_version == job.pipeline_version
    assert chunk.embedding_model == "test-embed"
    assert chunk.char_count == len(chunk.text)
    assert len(chunk.embedding) == 1536
    assert repository.derived[document.id] == 1

    stage_heartbeats = [
        item for item in repository.heartbeats if item["stage"] is not None
    ]
    assert [item["stage"] for item in stage_heartbeats] == [
        "extracting",
        "chunking",
        "embedding",
    ]
    assert stage_heartbeats[0]["pages_processed"] == 0
    assert stage_heartbeats[1]["pages_total"] == 1
    assert stage_heartbeats[1]["pages_processed"] == 1
    assert stage_heartbeats[2]["chunks_created"] == 0
    assert repository.heartbeats[-1]["chunks_created"] == 1

    records = [
        record for record in caplog.records if record.name == "app.ingestion"
    ]
    messages = [record.getMessage() for record in records]
    assert "ingestion_started" in messages
    assert messages.count("ingestion_stage_started") == 3
    assert messages.count("ingestion_stage_completed") == 3
    assert "ingestion_finished" in messages

    payloads = [json.loads(JsonFormatter().format(record)) for record in records]
    started = next(item for item in payloads if item["message"] == "ingestion_started")
    assert started["job_id"] == str(job.id)
    assert started["document_id"] == str(document.id)
    assert started["attempt"] == 1
    assert started["pipeline_version"] == "1"
    completed = next(
        item
        for item in payloads
        if item["message"] == "ingestion_stage_completed" and item["stage"] == "extracting"
    )
    assert "duration_ms" in completed
    finished_payload = next(
        item for item in payloads if item["message"] == "ingestion_finished"
    )
    assert finished_payload["state"] == "completed"
    assert finished_payload["pages_total"] == 1
    assert finished_payload["pages_processed"] == 1
    assert finished_payload["chunks_created"] == 1
    assert "duration_ms" in finished_payload

    serialized = json.dumps(payloads)
    assert "The body text is here." not in serialized
    assert "super-secret-key" not in serialized


async def test_pipeline_partially_completes_with_page_errors_and_keeps_chunks() -> None:
    extraction = ExtractionResult(
        pages=[
            PageContent(
                page_number=1,
                text="A readable page.",
                extraction_method="text",
                headings=[],
            )
        ],
        page_errors=[
            {
                "page": 2,
                "code": "ocr_unavailable",
                "message": "OCR is required for this page, but Tesseract is not available.",
            }
        ],
        pages_total=2,
    )
    repository, _, pipeline, document, job = make_pipeline(
        extractor=FakeExtractor(extraction)
    )

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "partially_completed"
    assert job.error_code == "ocr_unavailable"
    assert "1 page(s)" in (job.error_message or "")
    assert job.page_errors == extraction.page_errors
    assert job.pages_total == 2
    assert job.pages_processed == 2
    assert job.chunks_created == 1
    assert len(repository.pages[document.id]) == 1
    assert len(repository.chunks[document.id]) == 1
    assert repository.derived[document.id] == 1


async def test_pipeline_fails_when_no_text_extracted_and_clears_derived_rows() -> None:
    extraction = ExtractionResult(pages=[], page_errors=[], pages_total=1)
    repository, _, pipeline, document, job = make_pipeline(
        extractor=FakeExtractor(extraction)
    )
    repository.chunks[document.id] = [object()]  # type: ignore[list-item]
    repository.derived[document.id] = 1

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "no_text_extracted"
    assert job.error_message == "No text could be extracted from the document."
    assert job.page_errors == []
    assert repository.chunks[document.id] == []
    assert repository.pages[document.id] == []
    assert repository.derived[document.id] == 0


async def test_pipeline_fails_for_unavailable_ocr_when_no_page_has_text() -> None:
    page_error = {
        "page": 1,
        "code": "ocr_unavailable",
        "message": "OCR is required for this page, but Tesseract is not available.",
    }
    extraction = ExtractionResult(
        pages=[],
        page_errors=[page_error],
        pages_total=1,
    )
    repository, _, pipeline, document, job = make_pipeline(
        extractor=FakeExtractor(extraction)
    )

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "ocr_unavailable"
    assert job.page_errors == [page_error]
    assert repository.derived[document.id] == 0


async def test_pipeline_failed_embedding_cleans_up_persisted_pages() -> None:
    embedder = FakeEmbeddingClient(
        should_fail=PipelineError(
            "embedding_provider_error",
            "Embedding provider failed after 4 attempts.",
        )
    )
    repository, _, pipeline, document, job = make_pipeline(
        extractor=FakeExtractor(completed_extraction()),
        embedder=embedder,
    )

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "embedding_provider_error"
    assert job.chunks_created == 0
    assert repository.pages[document.id] == []
    assert repository.chunks[document.id] == []
    assert repository.derived[document.id] == 0


async def test_pipeline_handles_fatal_extraction_error() -> None:
    extractor = FakeExtractor(
        error=PipelineError("pdf_invalid", "The PDF could not be read.")
    )
    repository, _, pipeline, document, job = make_pipeline(extractor=extractor)

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "pdf_invalid"
    assert job.error_message == "The PDF could not be read."
    assert repository.derived[document.id] == 0


async def test_pipeline_maps_missing_stored_object_to_storage_unavailable() -> None:
    repository, storage, pipeline, document, job = make_pipeline(
        extractor=FakeExtractor(completed_extraction())
    )
    storage.objects.clear()

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "storage_unavailable"
    assert "stored original" in (job.error_message or "").lower()
    assert repository.derived[document.id] == 0


async def test_pipeline_hides_unexpected_internal_error_details(caplog: Any) -> None:
    caplog.set_level(logging.INFO, logger="app.ingestion")
    secret = "document secret text and sk-secret"
    extractor = FakeExtractor(error=RuntimeError(secret))
    repository, _, pipeline, document, job = make_pipeline(extractor=extractor)

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "internal_error"
    assert job.error_message == "An unexpected error occurred during ingestion."
    assert repository.derived[document.id] == 0
    rendered = "\n".join(
        json.dumps(
            json.loads(JsonFormatter().format(record)),
            default=str,
        )
        for record in caplog.records
        if record.name == "app.ingestion"
    )
    assert secret not in rendered


async def test_pipeline_uses_snapshot_parameters_over_current_settings() -> None:
    snapshot = build_settings(
        chunk_max_chars=200,
        chunk_overlap_chars=20,
        embedding_model="snapshot-embed",
    )
    current = build_settings(
        chunk_max_chars=40,
        chunk_overlap_chars=5,
        embedding_model="current-embed",
    )
    extraction = ExtractionResult(
        pages=[
            PageContent(
                page_number=1,
                text="word " * 30,
                extraction_method="text",
                headings=[],
            )
        ],
        page_errors=[],
        pages_total=1,
    )
    chunker = FakeChunker(
        [
            ChunkDraft(
                text="snapshot chunk",
                page_start=1,
                page_end=1,
                section_path=(),
            )
        ]
    )
    repository, _, pipeline, document, job = make_pipeline(
        settings=current,
        snapshot_settings=snapshot,
        extractor=FakeExtractor(extraction),
        chunker=chunker,
    )

    finished = await pipeline.run(job.id)

    assert finished is job
    assert chunker.calls == [
        {
            "pages": extraction.pages,
            "max_chars": 200,
            "overlap_chars": 20,
        }
    ]
    chunk = repository.chunks[document.id][0]
    assert chunk.embedding_model == "snapshot-embed"


async def test_pipeline_claim_exit_returns_none_without_running_stages(caplog: Any) -> None:
    caplog.set_level(logging.INFO, logger="app.ingestion")
    extractor = FakeExtractor(completed_extraction())
    repository, _, pipeline, document, job = make_pipeline(extractor=extractor)
    job.state = "completed"

    result = await pipeline.run(job.id)

    assert result is None
    assert extractor.calls == []
    assert repository.pages == {}
    assert repository.chunks == {}
    messages = [record.getMessage() for record in caplog.records]
    assert "ingestion_claim_exited" in messages


async def test_pipeline_routes_missing_document_to_failed_storage_error() -> None:
    repository, _, pipeline, document, job = make_pipeline(
        extractor=FakeExtractor(completed_extraction())
    )
    repository.documents.clear()

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "failed"
    assert job.error_code == "storage_unavailable"
    assert repository.derived[document.id] == 0


def test_pipeline_failure_helpers_cover_mixed_page_error_codes() -> None:
    from app.pipeline.orchestrator import _failure_details

    code, message = _failure_details(
        [
            {"page": 1, "code": "ocr_unavailable", "message": "OCR missing"},
            {"page": 2, "code": "no_text_extracted", "message": "No text"},
        ]
    )
    assert code == "no_text_extracted"
    assert message == "No text could be extracted from the document."


async def test_pipeline_runs_real_extraction_and_chunking_on_digital_fixture() -> None:
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "digital-text.pdf"
    settings = build_settings(
        chunk_max_chars=120,
        chunk_overlap_chars=20,
        ocr_min_text_chars=50,
        embedding_model="test-embed",
    )
    repository, storage, pipeline, document, job = make_pipeline(settings=settings)
    storage.objects[document.storage_key] = fixture.read_bytes()

    finished = await pipeline.run(job.id)

    assert finished is job
    assert job.state == "completed"
    assert job.pages_total == 3
    assert job.pages_processed == 3
    assert job.chunks_created > 3
    pages = repository.pages[document.id]
    assert [page.page_number for page in pages] == [1, 2, 3]
    assert [page.extraction_method for page in pages] == ["text", "text", "text"]
    assert [page.headings for page in pages] == [
        ["Introduction"],
        ["Methods"],
        ["Results"],
    ]
    chunks = repository.chunks[document.id]
    assert {tuple(chunk.section_path) for chunk in chunks} == {
        ("Introduction",),
        ("Methods",),
        ("Results",),
    }
    assert all(len(chunk.text) <= 120 for chunk in chunks)
    assert all(chunk.ingestion_version == job.pipeline_version for chunk in chunks)
    assert all(chunk.source_filename == "report.pdf" for chunk in chunks)
