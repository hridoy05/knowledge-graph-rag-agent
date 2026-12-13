from __future__ import annotations

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: str
    version: str


class ReadinessResponse(BaseModel):
    status: str
    version: str
    dependencies: dict[str, str]
