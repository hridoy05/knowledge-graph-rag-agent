from __future__ import annotations

import asyncio
from pathlib import Path, PurePosixPath
from uuid import uuid4

from app.storage.base import StorageError, StorageObjectNotFound


class LocalObjectStorage:
    """Store objects on the local filesystem under a configured root directory."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir)

    def _resolve(self, key: str) -> Path:
        posix_key = PurePosixPath(key)
        if (
            not key
            or "\\" in key
            or posix_key.is_absolute()
            or ".." in posix_key.parts
        ):
            raise StorageError(f"Invalid storage key: {key!r}", code="invalid_storage_key")
        root = self.root_dir.resolve()
        path = (root / Path(*posix_key.parts)).resolve()
        if root not in path.parents:
            raise StorageError(f"Invalid storage key: {key!r}", code="invalid_storage_key")
        return path

    def _put_sync(self, key: str, data: bytes) -> None:
        path = self._resolve(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
            try:
                temp_path.write_bytes(data)
                temp_path.replace(path)
            finally:
                temp_path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Failed to store object: {key}") from exc

    def _get_sync(self, key: str) -> bytes:
        path = self._resolve(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise StorageObjectNotFound(key) from exc
        except OSError as exc:
            raise StorageError(f"Failed to read object: {key}") from exc

    def _delete_sync(self, key: str) -> None:
        path = self._resolve(key)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Failed to delete object: {key}") from exc

    async def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        await asyncio.to_thread(self._put_sync, key, data)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_sync, key)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._delete_sync, key)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(lambda: self._resolve(key).is_file())
