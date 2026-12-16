from __future__ import annotations

from app.jobs.celery_app import create_celery_app
from app.jobs.tasks import build_process_ingestion_task
from app.settings import get_settings

settings = get_settings()
celery_app = create_celery_app(settings)
process_ingestion_job = build_process_ingestion_task(celery_app, settings)

__all__ = ["celery_app", "process_ingestion_job"]
