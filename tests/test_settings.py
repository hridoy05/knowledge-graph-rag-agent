from __future__ import annotations

import pytest
from pydantic import ValidationError

from tests.conftest import build_settings


def test_missing_required_variable_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_HOST", raising=False)

    with pytest.raises(ValidationError) as excinfo:
        build_settings(postgres_host=None)  # type: ignore[arg-type]

    assert "postgres_host" in str(excinfo.value)


def test_example_configuration_builds_database_url() -> None:
    settings = build_settings()

    assert settings.database_url == "postgresql://kgrag:kgrag@localhost:5433/kgrag"
    assert settings.async_database_url == "postgresql+asyncpg://kgrag:kgrag@localhost:5433/kgrag"
    assert settings.cors_origin_list == ["http://localhost:3000"]


def test_document_ingestion_settings_defaults() -> None:
    settings = build_settings()

    assert settings.upload_max_bytes == 25 * 1024 * 1024
    assert settings.upload_allowed_extension_list == [".pdf"]
    assert settings.upload_allowed_content_type_list == ["application/pdf"]
    assert settings.storage_backend == "local"
    assert settings.storage_local_dir == "var/uploads"
    assert settings.chunk_max_chars == 2000
    assert settings.chunk_overlap_chars == 200
    assert settings.ocr_min_text_chars == 50
    assert settings.embedding_model == "text-embedding-3-small"
    assert settings.embedding_batch_size == 64
    assert settings.embedding_max_retries == 3
    assert settings.ingestion_stale_seconds == 300
    assert settings.ingestion_timeout_seconds == 3600
    assert settings.local_owner_id == "local-owner"


def test_upload_lists_split_on_commas() -> None:
    settings = build_settings(
        upload_allowed_extensions=".pdf, .txt",
        upload_allowed_content_types="application/pdf, text/plain",
    )

    assert settings.upload_allowed_extension_list == [".pdf", ".txt"]
    assert settings.upload_allowed_content_type_list == ["application/pdf", "text/plain"]


def test_r2_backend_without_credentials_names_missing_variables() -> None:
    with pytest.raises(ValidationError) as excinfo:
        build_settings(storage_backend="r2")

    message = str(excinfo.value)
    for variable in (
        "R2_ACCOUNT_ID",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET",
    ):
        assert variable in message


def test_r2_backend_with_credentials_is_accepted() -> None:
    settings = build_settings(
        storage_backend="r2",
        r2_account_id="account",
        r2_access_key_id="key",
        r2_secret_access_key="secret",
        r2_bucket="bucket",
    )

    assert settings.storage_backend == "r2"


def test_cors_origins_split_on_commas() -> None:
    settings = build_settings(cors_origins="http://localhost:3000, http://localhost:3001")

    assert settings.cors_origin_list == [
        "http://localhost:3000",
        "http://localhost:3001",
    ]
