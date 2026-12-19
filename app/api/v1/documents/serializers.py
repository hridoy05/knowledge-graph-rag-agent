from __future__ import annotations

from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.schemas import (
    ChunkResponse,
    DocumentPageResponse,
    DocumentResponse,
    IngestionStatusResponse,
    PageErrorResponse,
)


def to_ingestion_status(job: IngestionJob) -> IngestionStatusResponse:
    return IngestionStatusResponse(
        state=job.state,
        stage=job.stage,
        pages_processed=job.pages_processed,
        pages_total=job.pages_total,
        chunks_created=job.chunks_created,
        attempt=job.attempt,
        pipeline_version=job.pipeline_version,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
        error_code=job.error_code,
        error_message=job.error_message,
        page_errors=[
            PageErrorResponse(
                page=int(item["page"]),
                code=str(item["code"]),
                message=str(item["message"]),
            )
            for item in (job.page_errors or [])
        ],
    )


def to_document_response(document: Document, job: IngestionJob) -> DocumentResponse:
    return DocumentResponse(
        id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        checksum_sha256=document.checksum_sha256,
        created_at=document.created_at,
        updated_at=document.updated_at,
        ingestion=to_ingestion_status(job),
    )


def to_page_response(page: DocumentPage) -> DocumentPageResponse:
    return DocumentPageResponse(
        page_number=page.page_number,
        text=page.text,
        extraction_method=page.extraction_method,
        headings=list(page.headings or []),
        char_count=page.char_count,
    )


def to_chunk_response(chunk: Chunk) -> ChunkResponse:
    return ChunkResponse(
        id=chunk.id,
        chunk_index=chunk.chunk_index,
        text=chunk.text,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        section_path=list(chunk.section_path or []),
        source_filename=chunk.source_filename,
        ingestion_version=chunk.ingestion_version,
        char_count=chunk.char_count,
    )
