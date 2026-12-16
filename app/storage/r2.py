from __future__ import annotations

import asyncio
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.settings import Settings
from app.storage.base import StorageError, StorageObjectNotFound


class R2ObjectStorage:
    """Cloudflare R2 (S3-compatible) object storage backend."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.bucket = self._require_setting(settings.r2_bucket, "R2_BUCKET")
        account_id = self._require_setting(settings.r2_account_id, "R2_ACCOUNT_ID")
        access_key_id = self._require_setting(settings.r2_access_key_id, "R2_ACCESS_KEY_ID")
        secret_access_key = self._require_setting(
            settings.r2_secret_access_key, "R2_SECRET_ACCESS_KEY"
        )
        self._client = client or boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
        )

    @staticmethod
    def _require_setting(value: str | None, name: str) -> str:
        if not value:
            raise ValueError(f"STORAGE_BACKEND=r2 requires {name} to be set")
        return value

    @staticmethod
    def _is_not_found(exc: ClientError) -> bool:
        error = exc.response.get("Error", {})
        code = str(error.get("Code", ""))
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        return code in {"NoSuchKey", "NotFound", "404"} or status == 404

    @staticmethod
    def _error_message(exc: Exception) -> str:
        if isinstance(exc, ClientError):
            error = exc.response.get("Error", {})
            code = str(error.get("Code", "unknown"))
            message = str(error.get("Message", "storage request failed"))
            return f"{code}: {message}"
        return type(exc).__name__

    def _put_sync(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self._client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
        except (ClientError, BotoCoreError) as exc:
            raise StorageError(
                f"Failed to store object {key}: {self._error_message(exc)}",
                code="storage_put_failed",
            ) from exc

    def _get_sync(self, key: str) -> bytes:
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=key)
            body = response["Body"]
            try:
                return body.read()
            finally:
                close = getattr(body, "close", None)
                if close is not None:
                    close()
        except ClientError as exc:
            if self._is_not_found(exc):
                raise StorageObjectNotFound(key) from exc
            raise StorageError(
                f"Failed to read object {key}: {self._error_message(exc)}",
                code="storage_get_failed",
            ) from exc
        except BotoCoreError as exc:
            raise StorageError(
                f"Failed to read object {key}: {self._error_message(exc)}",
                code="storage_get_failed",
            ) from exc

    def _delete_sync(self, key: str) -> None:
        try:
            self._client.delete_object(Bucket=self.bucket, Key=key)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError(
                f"Failed to delete object {key}: {self._error_message(exc)}",
                code="storage_delete_failed",
            ) from exc

    def _exists_sync(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as exc:
            if self._is_not_found(exc):
                return False
            raise StorageError(
                f"Failed to check object {key}: {self._error_message(exc)}",
                code="storage_check_failed",
            ) from exc
        except BotoCoreError as exc:
            raise StorageError(
                f"Failed to check object {key}: {self._error_message(exc)}",
                code="storage_check_failed",
            ) from exc

    async def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        await asyncio.to_thread(self._put_sync, key, data, content_type)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_sync, key)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._delete_sync, key)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._exists_sync, key)
