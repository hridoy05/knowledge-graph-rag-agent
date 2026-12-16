from __future__ import annotations

from app.settings import Settings
from app.storage.base import ObjectStorage
from app.storage.local import LocalObjectStorage
from app.storage.r2 import R2ObjectStorage


def create_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "r2":
        return R2ObjectStorage(settings)
    return LocalObjectStorage(settings.storage_local_dir)
