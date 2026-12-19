from __future__ import annotations

import io
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.settings import Settings
from app.storage import R2ObjectStorage, StorageError, StorageObjectNotFound
from tests.conftest import build_settings


class FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.content_types: dict[str, str] = {}
        self.failures: dict[str, Exception] = {}

    def _maybe_fail(self, operation: str) -> None:
        if operation in self.failures:
            raise self.failures[operation]

    def put_object(
        self, *, Bucket: str, Key: str, Body: bytes, ContentType: str
    ) -> dict[str, Any]:
        assert Bucket == "test-bucket"
        self._maybe_fail("put_object")
        self.objects[Key] = bytes(Body)
        self.content_types[Key] = ContentType
        return {}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        assert Bucket == "test-bucket"
        self._maybe_fail("get_object")
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "missing"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        assert Bucket == "test-bucket"
        self._maybe_fail("delete_object")
        self.objects.pop(Key, None)
        return {}

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        assert Bucket == "test-bucket"
        self._maybe_fail("head_object")
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject"
            )
        return {}


def _r2_settings() -> Settings:
    return build_settings(
        storage_backend="r2",
        r2_account_id="account",
        r2_access_key_id="key",
        r2_secret_access_key="secret",
        r2_bucket="test-bucket",
    )


async def test_r2_storage_round_trips_bytes() -> None:
    client = FakeS3Client()
    storage = R2ObjectStorage(_r2_settings(), client=client)
    data = b"%PDF-1.7 content"

    assert await storage.exists("documents/1/original.pdf") is False

    await storage.put("documents/1/original.pdf", data, content_type="application/pdf")

    assert client.objects["documents/1/original.pdf"] == data
    assert client.content_types["documents/1/original.pdf"] == "application/pdf"
    assert await storage.exists("documents/1/original.pdf") is True
    assert await storage.get("documents/1/original.pdf") == data

    await storage.delete("documents/1/original.pdf")

    assert await storage.exists("documents/1/original.pdf") is False
    with pytest.raises(StorageObjectNotFound):
        await storage.get("documents/1/original.pdf")


async def test_r2_storage_maps_client_errors_to_storage_errors() -> None:
    client = FakeS3Client()
    storage = R2ObjectStorage(_r2_settings(), client=client)
    client.failures["put_object"] = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}}, "PutObject"
    )
    client.failures["delete_object"] = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}}, "DeleteObject"
    )
    client.failures["head_object"] = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}}, "HeadObject"
    )

    with pytest.raises(StorageError) as put_error:
        await storage.put("k", b"data")
    assert put_error.value.code == "storage_put_failed"
    assert "Failed to store object" in put_error.value.message

    with pytest.raises(StorageError) as delete_error:
        await storage.delete("k")
    assert delete_error.value.code == "storage_delete_failed"

    with pytest.raises(StorageError) as exists_error:
        await storage.exists("k")
    assert exists_error.value.code == "storage_check_failed"


async def test_r2_storage_get_maps_non_missing_error() -> None:
    client = FakeS3Client()
    storage = R2ObjectStorage(_r2_settings(), client=client)
    client.failures["get_object"] = ClientError(
        {"Error": {"Code": "InternalError", "Message": "boom"}}, "GetObject"
    )

    with pytest.raises(StorageError) as excinfo:
        await storage.get("k")

    assert excinfo.value.code == "storage_get_failed"
    assert "InternalError" in excinfo.value.message


def test_r2_storage_requires_settings_when_constructed_from_settings() -> None:
    settings = _r2_settings()
    storage = R2ObjectStorage(settings)
    assert storage.bucket == "test-bucket"
