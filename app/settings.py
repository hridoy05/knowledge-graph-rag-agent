from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

StorageBackend = Literal["local", "r2"]


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Knowledge Graph RAG Agent"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False

    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"

    postgres_host: str
    postgres_port: int = 5433
    postgres_user: str
    postgres_password: str
    postgres_db: str

    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str

    redis_url: str

    openai_api_key: str | None = None
    health_check_timeout_seconds: float = 2.0

    upload_max_bytes: int = 25 * 1024 * 1024
    upload_allowed_extensions: str = ".pdf"
    upload_allowed_content_types: str = "application/pdf"

    storage_backend: StorageBackend = "local"
    storage_local_dir: str = "var/uploads"
    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_bucket: str | None = None

    chunk_max_chars: int = 2000
    chunk_overlap_chars: int = 200
    ocr_min_text_chars: int = 50

    embedding_model: str = "text-embedding-3-small"
    embedding_batch_size: int = 64
    embedding_max_retries: int = 3

    ingestion_stale_seconds: int = 300
    ingestion_timeout_seconds: int = 3600

    local_owner_id: str = "local-owner"

    @model_validator(mode="after")
    def validate_storage_settings(self) -> Self:
        if self.storage_backend == "r2":
            required = {
                "R2_ACCOUNT_ID": self.r2_account_id,
                "R2_ACCESS_KEY_ID": self.r2_access_key_id,
                "R2_SECRET_ACCESS_KEY": self.r2_secret_access_key,
                "R2_BUCKET": self.r2_bucket,
            }
            missing = [name for name, value in required.items() if not value]
            if missing:
                raise ValueError(
                    "STORAGE_BACKEND=r2 requires the following environment variables: "
                    + ", ".join(missing)
                )
        return self

    @property
    def database_url(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def async_database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_allowed_extension_list(self) -> list[str]:
        return [
            value.strip().lower()
            for value in self.upload_allowed_extensions.split(",")
            if value.strip()
        ]

    @property
    def upload_allowed_content_type_list(self) -> list[str]:
        return [
            value.strip().lower()
            for value in self.upload_allowed_content_types.split(",")
            if value.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
