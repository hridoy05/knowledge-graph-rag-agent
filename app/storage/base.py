from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID


class StorageError(Exception):
    """Actionable object storage failure."""

    def __init__(self, message: str, code: str = "storage_error") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class StorageObjectNotFound(StorageError):
    def __init__(self, key: str) -> None:
        super().__init__(f"Stored object not found: {key}", code="storage_object_not_found")


@runtime_checkable
class ObjectStorage(Protocol):
    async def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...


def build_document_key(document_id: UUID) -> str:
    """Return a system-generated key for a document's original file."""
    return f"documents/{document_id}/original.pdf"
