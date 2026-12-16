from __future__ import annotations

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.v1 import documents as documents_module
from app.auth import Principal, UploadPolicy, get_principal, get_upload_policy
from app.jobs.dispatch import get_enqueuer
from app.main import create_app
from app.models import Document, IngestionJob
from app.services.ingestion_jobs import build_attempt_job
from app.settings import Settings
from tests.conftest import build_settings
from tests.fakes import FakeEnqueuer, FakeRepository, FakeStorage

PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


class DenyUploadPolicy(UploadPolicy):
    def can_upload(self, principal: Principal) -> bool:
        return False


@contextmanager
def make_client(
    repository: FakeRepository,
    storage: FakeStorage,
    enqueuer: FakeEnqueuer,
    *,
    settings: Settings | None = None,
    principal: Principal | None = None,
    policy: UploadPolicy | None = None,
) -> Iterator[TestClient]:
    app = create_app(settings or build_settings())
    app.dependency_overrides[documents_module.get_repository] = lambda: repository
    app.dependency_overrides[documents_module.get_storage] = lambda: storage
    app.dependency_overrides[get_enqueuer] = lambda: enqueuer
    if principal is not None:
        app.dependency_overrides[get_principal] = lambda: principal
    if policy is not None:
        app.dependency_overrides[get_upload_policy] = lambda: policy
    with TestClient(app) as client:
        yield client


def add_document(
    repository: FakeRepository,
    *,
    owner: str = "local-owner",
    filename: str = "report.pdf",
    created_at: datetime | None = None,
    state: str = "queued",
    attempt: int = 1,
    updated_at: datetime | None = None,
    settings: Settings | None = None,
) -> tuple[Document, IngestionJob]:
    timestamp = created_at or datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    document = Document(
        id=uuid4(),
        owner_id=owner,
        filename=filename,
        content_type="application/pdf",
        size_bytes=100,
        checksum_sha256="checksum",
        storage_backend="local",
        storage_key=f"documents/{uuid4()}/original.pdf",
        created_at=timestamp,
        updated_at=timestamp,
    )
    job = build_attempt_job(
        document.id,
        attempt,
        settings or build_settings(),
        now=timestamp,
    )
    job.state = state
    job.updated_at = updated_at or timestamp
    repository.documents[document.id] = document
    repository.jobs[job.id] = job
    return document, job


def test_upload_success_returns_queued_document_and_preserves_original() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()

    with make_client(repository, storage, enqueuer) as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("report.pdf", PDF_BYTES, "application/pdf")},
        )

    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "report.pdf"
    assert body["content_type"] == "application/pdf"
    assert body["size_bytes"] == len(PDF_BYTES)
    assert body["checksum_sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    ingestion = body["ingestion"]
    assert ingestion["state"] == "queued"
    assert ingestion["attempt"] == 1
    assert ingestion["pipeline_version"] == "1"
    assert ingestion["stage"] is None
    assert ingestion["pages_processed"] == 0
    assert ingestion["pages_total"] is None
    assert ingestion["chunks_created"] == 0
    assert ingestion["error_code"] is None
    assert ingestion["error_message"] is None
    assert ingestion["page_errors"] == []

    document_id = UUID(body["id"])
    assert set(repository.documents) == {document_id}
    stored_document = repository.documents[document_id]
    assert stored_document.owner_id == "local-owner"
    key = f"documents/{document_id}/original.pdf"
    assert stored_document.storage_key == key
    assert storage.objects == {key: PDF_BYTES}
    assert len(repository.jobs) == 1
    job = next(iter(repository.jobs.values()))
    assert job.document_id == document_id
    assert job.state == "queued"
    assert enqueuer.calls == [job.id]


def test_upload_records_acting_principal_as_owner() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="alice"),
    ) as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("report.pdf", PDF_BYTES, "application/pdf")},
        )

    assert response.status_code == 201
    stored_document = next(iter(repository.documents.values()))
    assert stored_document.owner_id == "alice"


def test_upload_denied_by_policy_creates_nothing() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()

    with make_client(
        repository,
        storage,
        enqueuer,
        policy=DenyUploadPolicy(),
    ) as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("report.pdf", PDF_BYTES, "application/pdf")},
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "upload_forbidden"
    assert repository.documents == {}
    assert repository.jobs == {}
    assert storage.put_calls == []
    assert storage.objects == {}
    assert enqueuer.calls == []


def _assert_upload_rejected(
    *,
    expected_status: int,
    expected_code: str,
    files: dict[str, tuple[str, bytes, str]] | None = None,
    data: dict[str, str] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    with make_client(
        repository, storage, enqueuer, settings=settings
    ) as client:
        if files is not None:
            response = client.post("/api/v1/documents", files=files)
        else:
            response = client.post("/api/v1/documents", data=data)
    assert response.status_code == expected_status
    body = response.json()
    assert body["error"]["code"] == expected_code
    assert repository.documents == {}
    assert repository.jobs == {}
    assert storage.put_calls == []
    assert storage.objects == {}
    assert enqueuer.calls == []
    return body


def test_upload_rejects_unsupported_extension() -> None:
    _assert_upload_rejected(
        expected_status=415,
        expected_code="unsupported_file_type",
        files={"file": ("report.txt", PDF_BYTES, "text/plain")},
    )


def test_upload_rejects_pdf_extension_without_pdf_signature() -> None:
    _assert_upload_rejected(
        expected_status=415,
        expected_code="unsupported_file_type",
        files={"file": ("report.pdf", b"not a pdf", "application/pdf")},
    )


def test_upload_rejects_oversized_file_and_states_limit() -> None:
    max_bytes = len(PDF_BYTES) - 1
    body = _assert_upload_rejected(
        expected_status=413,
        expected_code="file_too_large",
        files={"file": ("report.pdf", PDF_BYTES, "application/pdf")},
        settings=build_settings(upload_max_bytes=max_bytes),
    )
    assert str(max_bytes) in body["error"]["message"]


def test_upload_rejects_missing_file() -> None:
    _assert_upload_rejected(
        expected_status=422,
        expected_code="validation_error",
        files={"other": ("report.pdf", PDF_BYTES, "application/pdf")},
    )


def test_upload_returns_503_and_cleans_up_when_enqueue_fails() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer(should_fail=True)

    with make_client(repository, storage, enqueuer) as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("report.pdf", PDF_BYTES, "application/pdf")},
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "queue_unavailable"
    assert repository.documents == {}
    assert repository.jobs == {}
    assert storage.objects == {}
    assert len(enqueuer.calls) == 1


def test_upload_config_returns_settings_limits() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    settings = build_settings(
        upload_max_bytes=123456,
        upload_allowed_extensions=".pdf",
        upload_allowed_content_types="application/pdf, application/x-pdf",
    )

    with make_client(
        repository, storage, enqueuer, settings=settings
    ) as client:
        response = client.get("/api/v1/documents/upload-config")

    assert response.status_code == 200
    assert response.json() == {
        "allowed_extensions": [".pdf"],
        "allowed_content_types": ["application/pdf", "application/x-pdf"],
        "max_bytes": 123456,
    }


def test_list_documents_is_owner_scoped_with_keyset_pagination() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    base = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    alice_one, _ = add_document(
        repository,
        owner="alice",
        filename="one.pdf",
        created_at=base - timedelta(minutes=1),
        state="completed",
    )
    alice_two, _ = add_document(
        repository,
        owner="alice",
        filename="two.pdf",
        created_at=base,
        state="processing",
    )
    add_document(
        repository,
        owner="bob",
        filename="bob.pdf",
        created_at=base + timedelta(minutes=1),
    )

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="alice"),
    ) as client:
        first = client.get("/api/v1/documents", params={"limit": 1})
        assert first.status_code == 200
        first_body = first.json()
        assert [item["filename"] for item in first_body["items"]] == ["two.pdf"]
        assert first_body["items"][0]["id"] == str(alice_two.id)
        assert first_body["items"][0]["content_type"] == "application/pdf"
        assert first_body["items"][0]["size_bytes"] == 100
        assert first_body["items"][0]["ingestion_state"] == "processing"
        cursor = first_body["next_cursor"]
        assert cursor is not None

        second = client.get(
            "/api/v1/documents", params={"limit": 1, "cursor": cursor}
        )
        assert second.status_code == 200
        second_body = second.json()
        assert [item["filename"] for item in second_body["items"]] == ["one.pdf"]
        assert second_body["items"][0]["id"] == str(alice_one.id)
        assert second_body["items"][0]["ingestion_state"] == "completed"
        assert second_body["next_cursor"] is None


def test_document_detail_reports_all_ingestion_status_fields() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    document, job = add_document(repository, owner="alice")
    timestamp = datetime(2026, 1, 2, 9, 30, tzinfo=UTC)
    job.state = "partially_completed"
    job.stage = "embedding"
    job.pages_total = 3
    job.pages_processed = 3
    job.chunks_created = 2
    job.attempt = 2
    job.pipeline_version = "1"
    job.started_at = timestamp
    job.finished_at = timestamp + timedelta(seconds=5)
    job.updated_at = timestamp
    job.error_code = "ocr_unavailable"
    job.error_message = "One page could not be read"
    job.page_errors = [
        {"page": 2, "code": "ocr_unavailable", "message": "OCR unavailable"}
    ]

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="alice"),
    ) as client:
        response = client.get(f"/api/v1/documents/{document.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(document.id)
    assert body["filename"] == "report.pdf"
    assert body["checksum_sha256"] == "checksum"
    ingestion = body["ingestion"]
    assert ingestion["state"] == "partially_completed"
    assert ingestion["stage"] == "embedding"
    assert ingestion["pages_total"] == 3
    assert ingestion["pages_processed"] == 3
    assert ingestion["chunks_created"] == 2
    assert ingestion["attempt"] == 2
    assert ingestion["pipeline_version"] == "1"
    assert ingestion["started_at"] is not None
    assert ingestion["finished_at"] is not None
    assert ingestion["error_code"] == "ocr_unavailable"
    assert ingestion["error_message"] == "One page could not be read"
    assert ingestion["page_errors"] == [
        {"page": 2, "code": "ocr_unavailable", "message": "OCR unavailable"}
    ]


def test_document_detail_hides_other_owners_document() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    document, _ = add_document(repository, owner="alice")

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="bob"),
    ) as client:
        response = client.get(f"/api/v1/documents/{document.id}")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Document not found."}
    }


def test_retry_failed_and_partially_completed_documents() -> None:
    for state in ("failed", "partially_completed"):
        repository = FakeRepository()
        storage = FakeStorage()
        enqueuer = FakeEnqueuer()
        document, old_job = add_document(
            repository, owner="alice", state=state, attempt=1
        )

        with make_client(
            repository,
            storage,
            enqueuer,
            principal=Principal(id="alice"),
        ) as client:
            response = client.post(
                f"/api/v1/documents/{document.id}/ingestion/retry"
            )

        assert response.status_code == 202
        body = response.json()
        assert body["state"] == "queued"
        assert body["attempt"] == 2
        assert body["error_code"] is None
        assert old_job.state == state
        assert len(repository.jobs) == 2
        new_jobs = [job for job in repository.jobs.values() if job.id != old_job.id]
        assert len(new_jobs) == 1
        assert enqueuer.calls == [new_jobs[0].id]


def test_retry_stale_job_marks_old_interrupted_and_queues_new_attempt() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    stale_time = datetime(2026, 1, 1, 11, 0, tzinfo=UTC)
    document, old_job = add_document(
        repository,
        owner="alice",
        state="processing",
        attempt=1,
        created_at=stale_time,
        updated_at=stale_time,
    )
    repository.derived[document.id] = 1

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="alice"),
    ) as client:
        response = client.post(
            f"/api/v1/documents/{document.id}/ingestion/retry"
        )

    assert response.status_code == 202
    assert response.json()["state"] == "queued"
    assert response.json()["attempt"] == 2
    assert old_job.state == "failed"
    assert old_job.error_code == "ingestion_interrupted"
    assert repository.derived[document.id] == 0


def test_retry_rejects_active_and_completed_ingestions() -> None:
    for state, expected_code, expected_status in (
        ("queued", "ingestion_in_progress", 409),
        ("processing", "ingestion_in_progress", 409),
        ("completed", "ingestion_completed", 409),
    ):
        repository = FakeRepository()
        storage = FakeStorage()
        enqueuer = FakeEnqueuer()
        document, job = add_document(
            repository,
            owner="alice",
            state=state,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        repository.derived[document.id] = 2

        with make_client(
            repository,
            storage,
            enqueuer,
            principal=Principal(id="alice"),
        ) as client:
            response = client.post(
                f"/api/v1/documents/{document.id}/ingestion/retry"
            )

        assert response.status_code == expected_status
        assert response.json()["error"]["code"] == expected_code
        assert len(repository.jobs) == 1
        assert job.state == state
        assert repository.derived[document.id] == 2
        assert enqueuer.calls == []


def test_retry_of_other_owners_document_is_not_found() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    document, _ = add_document(repository, owner="alice", state="failed")

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="bob"),
    ) as client:
        response = client.post(
            f"/api/v1/documents/{document.id}/ingestion/retry"
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert len(repository.jobs) == 1
    assert enqueuer.calls == []


def test_retry_enqueue_failure_cleans_up_new_job() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer(should_fail=True)
    document, old_job = add_document(repository, owner="alice", state="failed")

    with make_client(
        repository,
        storage,
        enqueuer,
        principal=Principal(id="alice"),
    ) as client:
        response = client.post(
            f"/api/v1/documents/{document.id}/ingestion/retry"
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "queue_unavailable"
    assert list(repository.jobs) == [old_job.id]
    assert repository.deleted_jobs


def test_upload_uses_local_owner_setting_for_principal_resolution() -> None:
    repository = FakeRepository()
    storage = FakeStorage()
    enqueuer = FakeEnqueuer()
    settings = build_settings(local_owner_id="owner-42")

    with make_client(
        repository, storage, enqueuer, settings=settings
    ) as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("report.pdf", PDF_BYTES, "application/pdf")},
        )

    assert response.status_code == 201
    stored_document = next(iter(repository.documents.values()))
    assert stored_document.owner_id == "owner-42"
