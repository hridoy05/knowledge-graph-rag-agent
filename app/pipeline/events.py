from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.models import IngestionJob


class IngestionEventLogger:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger("app.ingestion")

    @staticmethod
    def _job_fields(job: IngestionJob) -> dict[str, Any]:
        return {
            "job_id": str(job.id),
            "document_id": str(job.document_id),
            "attempt": job.attempt,
            "pipeline_version": job.pipeline_version,
        }

    def started(self, job: IngestionJob) -> None:
        self.logger.info(
            "ingestion_started",
            extra=self._job_fields(job),
        )

    def stage_started(self, job: IngestionJob, stage: str) -> None:
        self.logger.info(
            "ingestion_stage_started",
            extra={**self._job_fields(job), "stage": stage},
        )

    def stage_completed(
        self,
        job: IngestionJob,
        stage: str,
        *,
        duration_ms: float,
        pages_total: int | None = None,
        pages_processed: int | None = None,
        chunks_created: int | None = None,
    ) -> None:
        extra: dict[str, Any] = {
            **self._job_fields(job),
            "stage": stage,
            "duration_ms": duration_ms,
        }
        if pages_total is not None:
            extra["pages_total"] = pages_total
        if pages_processed is not None:
            extra["pages_processed"] = pages_processed
        if chunks_created is not None:
            extra["chunks_created"] = chunks_created
        self.logger.info("ingestion_stage_completed", extra=extra)

    def finished(
        self,
        job: IngestionJob,
        *,
        state: str,
        duration_ms: float,
        pages_total: int | None,
        pages_processed: int | None,
        chunks_created: int | None,
        error_code: str | None = None,
    ) -> None:
        extra: dict[str, Any] = {
            **self._job_fields(job),
            "state": state,
            "duration_ms": duration_ms,
        }
        if pages_total is not None:
            extra["pages_total"] = pages_total
        if pages_processed is not None:
            extra["pages_processed"] = pages_processed
        if chunks_created is not None:
            extra["chunks_created"] = chunks_created
        if error_code is not None:
            extra["error_code"] = error_code
        self.logger.info("ingestion_finished", extra=extra)

    def error(
        self,
        job: IngestionJob,
        *,
        stage: str | None,
        error_code: str,
        duration_ms: float,
    ) -> None:
        extra: dict[str, Any] = {
            **self._job_fields(job),
            "error_code": error_code,
            "duration_ms": duration_ms,
        }
        if stage is not None:
            extra["stage"] = stage
        self.logger.error("ingestion_error", extra=extra)

    def claim_exited(self, job_id: UUID) -> None:
        self.logger.info(
            "ingestion_claim_exited",
            extra={"job_id": str(job_id)},
        )
