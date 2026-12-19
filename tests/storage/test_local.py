from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from app.storage import (
    LocalObjectStorage,
    ObjectStorage,
    StorageError,
    StorageObjectNotFound,
    build_document_key,
)


def test_build_document_key_is_system_generated() -> None:
    document_id = uuid4()

    key = build_document_key(document_id)

    assert key == f"documents/{document_id}/original.pdf"


def test_local_storage_implements_protocol(tmp_path: Path) -> None:
    assert isinstance(LocalObjectStorage(tmp_path), ObjectStorage)


async def test_local_storage_round_trips_bytes(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path)
    key = build_document_key(uuid4())
    data = b"%PDF-1.7\x00binary data"

    assert await storage.exists(key) is False

    await storage.put(key, data, content_type="application/pdf")

    assert await storage.exists(key) is True
    assert await storage.get(key) == data
    assert (tmp_path / key).read_bytes() == data

    await storage.delete(key)

    assert await storage.exists(key) is False
    with pytest.raises(StorageObjectNotFound):
        await storage.get(key)


async def test_local_storage_delete_missing_object_is_idempotent(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path)

    await storage.delete("documents/missing/original.pdf")


async def test_local_storage_rejects_path_traversal(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path)

    with pytest.raises(StorageError) as excinfo:
        await storage.put("../escape.pdf", b"data")

    assert excinfo.value.code == "invalid_storage_key"
    assert not (tmp_path.parent / "escape.pdf").exists()


async def test_local_storage_uses_configured_root(tmp_path: Path) -> None:
    root = tmp_path / "custom"
    storage = LocalObjectStorage(root)
    key = build_document_key(uuid4())

    await storage.put(key, b"content")

    assert (root / key).is_file()
