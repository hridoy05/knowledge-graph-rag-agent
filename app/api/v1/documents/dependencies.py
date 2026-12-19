from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.jobs.dispatch import JobEnqueuer, get_enqueuer
from app.repositories.ingestion import IngestionRepository, SqlAlchemyIngestionRepository
from app.services.ingestion_jobs import IngestionJobService
from app.storage import ObjectStorage


def get_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IngestionRepository:
    return SqlAlchemyIngestionRepository(session)


def get_storage(request: Request) -> ObjectStorage:
    storage: ObjectStorage = request.app.state.storage
    return storage


def get_job_service(
    request: Request,
    repository: Annotated[IngestionRepository, Depends(get_repository)],
    enqueuer: Annotated[JobEnqueuer, Depends(get_enqueuer)],
) -> IngestionJobService:
    return IngestionJobService(
        repository,
        request.app.state.settings,
        enqueuer,
    )
