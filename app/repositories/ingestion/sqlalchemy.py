from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.ingestion.sqlalchemy_documents import DocumentQueriesMixin
from app.repositories.ingestion.sqlalchemy_jobs import JobCommandsMixin


class SqlAlchemyIngestionRepository(DocumentQueriesMixin, JobCommandsMixin):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
