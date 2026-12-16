from __future__ import annotations

from celery import Celery

from app.settings import Settings


def create_celery_app(settings: Settings) -> Celery:
    app = Celery("knowledge-graph-rag-agent", broker=settings.redis_url)
    app.conf.update(
        task_ignore_result=True,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
    )
    return app
