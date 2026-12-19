from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.documents import lifecycle, listing, uploads
from app.api.v1.documents.dependencies import (
    get_job_service,
    get_repository,
    get_storage,
)

router = APIRouter(prefix="/documents", tags=["documents"])
uploads.register(router)
listing.register(router)
lifecycle.register(router)

__all__ = [
    "get_job_service",
    "get_repository",
    "get_storage",
    "router",
]
