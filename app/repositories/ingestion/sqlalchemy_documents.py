from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.pipeline.types import ChunkDraft, PageContent
from app.repositories.ingestion.pagination import (
    decode_cursor,
    encode_cursor,
    parse_sort_value,
    sort_column,
    sort_value_for_document,
)
from app.repositories.ingestion.types import (
    ACTIVE_INGESTION_STATES,
    DEFAULT_DOCUMENT_SORT,
    DOCUMENT_SORTS,
    DocumentDeleteResult,
    DocumentWithJob,
)


class DocumentQueriesMixin:
    session: AsyncSession

    async def add_document_with_job(self, document: Document, job: IngestionJob) -> None:
        try:
            self.session.add_all([document, job])
            await self.session.flush()
            await self.session.refresh(document)
            await self.session.refresh(job)
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def delete_document(self, document_id: UUID) -> None:
        try:
            await self.session.execute(delete(Document).where(Document.id == document_id))
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def get_document(self, document_id: UUID) -> Document | None:
        result = await self.session.execute(
            select(Document).where(Document.id == document_id)
        )
        return result.scalar_one_or_none()

    async def get_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> Document | None:
        result = await self.session.execute(
            select(Document).where(
                Document.id == document_id,
                Document.owner_id == owner_id,
            )
        )
        return result.scalar_one_or_none()

    async def _latest_jobs_for_documents(
        self, document_ids: list[UUID]
    ) -> dict[UUID, IngestionJob]:
        if not document_ids:
            return {}
        result = await self.session.execute(
            select(IngestionJob)
            .where(IngestionJob.document_id.in_(document_ids))
            .order_by(IngestionJob.document_id, IngestionJob.attempt.desc())
        )
        latest: dict[UUID, IngestionJob] = {}
        for job in result.scalars():
            latest.setdefault(job.document_id, job)
        return latest

    async def list_documents_for_owner(
        self,
        owner_id: str,
        limit: int,
        cursor: str | None,
        *,
        search: str | None = None,
        state: str | None = None,
        sort: str = DEFAULT_DOCUMENT_SORT,
    ) -> tuple[list[DocumentWithJob], str | None]:
        if sort not in DOCUMENT_SORTS:
            raise ValueError("Unsupported sort option")
        statement = select(Document).where(Document.owner_id == owner_id)
        if search:
            escaped = (
                search.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            statement = statement.where(
                Document.filename.ilike(f"%{escaped}%", escape="\\")
            )
        if state is not None:
            latest_state = (
                select(IngestionJob.state)
                .where(IngestionJob.document_id == Document.id)
                .order_by(IngestionJob.attempt.desc(), IngestionJob.created_at.desc())
                .limit(1)
                .scalar_subquery()
            )
            statement = statement.where(func.coalesce(latest_state, "failed") == state)
        sort_column_value = sort_column(sort)
        descending = sort.endswith("_desc")
        if cursor is not None:
            _, cursor_value, cursor_id = decode_cursor(cursor, expected_sort=sort)
            parsed_value = parse_sort_value(sort, cursor_value)
            if descending:
                statement = statement.where(
                    or_(
                        sort_column_value < parsed_value,
                        and_(
                            sort_column_value == parsed_value,
                            Document.id < cursor_id,
                        ),
                    )
                )
            else:
                statement = statement.where(
                    or_(
                        sort_column_value > parsed_value,
                        and_(
                            sort_column_value == parsed_value,
                            Document.id > cursor_id,
                        ),
                    )
                )
        if descending:
            statement = statement.order_by(sort_column_value.desc(), Document.id.desc())
        else:
            statement = statement.order_by(sort_column_value.asc(), Document.id.asc())
        statement = statement.limit(limit + 1)
        result = await self.session.execute(statement)
        documents = list(result.scalars())
        has_more = len(documents) > limit
        documents = documents[:limit]
        jobs = await self._latest_jobs_for_documents(
            [document.id for document in documents]
        )
        items = [
            DocumentWithJob(document=document, job=jobs.get(document.id))
            for document in documents
        ]
        next_cursor = (
            encode_cursor(
                sort,
                sort_value_for_document(sort, documents[-1]),
                documents[-1].id,
            )
            if has_more and documents
            else None
        )
        return items, next_cursor

    async def get_jobs_for_document(self, document_id: UUID) -> list[IngestionJob]:
        result = await self.session.execute(
            select(IngestionJob)
            .where(IngestionJob.document_id == document_id)
            .order_by(
                IngestionJob.attempt.asc(),
                IngestionJob.created_at.asc(),
                IngestionJob.id.asc(),
            )
        )
        return list(result.scalars())

    async def count_document_derived(self, document_id: UUID) -> tuple[int, int]:
        page_count = await self.session.scalar(
            select(func.count())
            .select_from(DocumentPage)
            .where(DocumentPage.document_id == document_id)
        )
        chunk_count = await self.session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == document_id)
        )
        return int(page_count or 0), int(chunk_count or 0)

    async def list_pages_for_document(
        self, document_id: UUID, limit: int, after: int | None
    ) -> tuple[list[DocumentPage], int | None]:
        statement = select(DocumentPage).where(DocumentPage.document_id == document_id)
        if after is not None:
            statement = statement.where(DocumentPage.page_number > after)
        statement = statement.order_by(DocumentPage.page_number.asc()).limit(limit + 1)
        result = await self.session.execute(statement)
        pages = list(result.scalars())
        has_more = len(pages) > limit
        pages = pages[:limit]
        next_after = pages[-1].page_number if has_more and pages else None
        return pages, next_after

    async def list_chunks_for_document(
        self, document_id: UUID, limit: int, after: int | None
    ) -> tuple[list[Chunk], int | None]:
        statement = select(Chunk).where(Chunk.document_id == document_id)
        if after is not None:
            statement = statement.where(Chunk.chunk_index > after)
        statement = statement.order_by(Chunk.chunk_index.asc()).limit(limit + 1)
        result = await self.session.execute(statement)
        chunks = list(result.scalars())
        has_more = len(chunks) > limit
        chunks = chunks[:limit]
        next_after = chunks[-1].chunk_index if has_more and chunks else None
        return chunks, next_after

    async def delete_document_for_owner(
        self, document_id: UUID, owner_id: str
    ) -> DocumentDeleteResult:
        try:
            document_result = await self.session.execute(
                select(Document)
                .where(Document.id == document_id, Document.owner_id == owner_id)
                .with_for_update()
            )
            document = document_result.scalar_one_or_none()
            if document is None:
                await self.session.rollback()
                return DocumentDeleteResult("not_found")
            job_result = await self.session.execute(
                select(IngestionJob)
                .where(IngestionJob.document_id == document.id)
                .order_by(IngestionJob.attempt.desc(), IngestionJob.created_at.desc())
                .limit(1)
                .with_for_update()
            )
            job = job_result.scalar_one_or_none()
            if job is not None and job.state in ACTIVE_INGESTION_STATES:
                await self.session.rollback()
                return DocumentDeleteResult("conflict")
            storage_key = document.storage_key
            await self.session.execute(delete(Document).where(Document.id == document.id))
            await self.session.commit()
            return DocumentDeleteResult("deleted", storage_key)
        except Exception:
            await self.session.rollback()
            raise

    async def add_pages(
        self,
        document_id: UUID,
        ingestion_job_id: UUID,
        pages: Sequence[PageContent],
    ) -> None:
        if not pages:
            return
        rows = [
            DocumentPage(
                document_id=document_id,
                ingestion_job_id=ingestion_job_id,
                page_number=page.page_number,
                text=page.text,
                extraction_method=page.extraction_method,
                headings=list(page.headings),
                char_count=page.char_count,
            )
            for page in pages
        ]
        try:
            self.session.add_all(rows)
            await self.session.flush()
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def add_chunks(
        self,
        document_id: UUID,
        ingestion_job_id: UUID,
        chunks: Sequence[ChunkDraft],
        embeddings: Sequence[Sequence[float]],
        *,
        source_filename: str,
        ingestion_version: str,
        embedding_model: str,
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Every chunk must have exactly one embedding")
        if not chunks:
            return
        rows = [
            Chunk(
                document_id=document_id,
                ingestion_job_id=ingestion_job_id,
                chunk_index=index,
                text=chunk.text,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                section_path=list(chunk.section_path),
                source_filename=source_filename,
                ingestion_version=ingestion_version,
                char_count=chunk.char_count,
                embedding=list(embedding),
                embedding_model=embedding_model,
            )
            for index, (chunk, embedding) in enumerate(
                zip(chunks, embeddings, strict=True)
            )
        ]
        try:
            self.session.add_all(rows)
            await self.session.flush()
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
