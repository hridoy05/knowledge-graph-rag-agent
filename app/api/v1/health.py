from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.health import gather_dependencies
from app.schemas import LivenessResponse, ReadinessResponse
from app.settings import Settings


def _settings(request: Request) -> Settings:
    return request.app.state.settings


router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=LivenessResponse)
async def liveness(request: Request) -> LivenessResponse:
    settings = _settings(request)
    return LivenessResponse(status="ok", version=settings.app_version)


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    settings = _settings(request)
    dependencies = await gather_dependencies(settings)
    healthy = all(value == "ok" for value in dependencies.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ok" if healthy else "degraded",
        version=settings.app_version,
        dependencies=dependencies,
    )
