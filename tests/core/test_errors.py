from __future__ import annotations

from fastapi.testclient import TestClient

from app.errors import AppError
from app.main import create_app
from app.settings import Settings


def test_not_found_uses_error_shape(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert isinstance(body["error"]["message"], str)


def test_app_error_uses_error_shape(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/boom")
    async def boom() -> None:
        raise AppError("boom", "kaboom", status_code=400)

    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get("/boom")

    assert response.status_code == 400
    assert response.json() == {"error": {"code": "boom", "message": "kaboom"}}


def test_validation_error_uses_error_shape(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/items")
    async def items(count: int) -> dict[str, int]:
        return {"count": count}

    with TestClient(app) as test_client:
        response = test_client.get("/items", params={"count": "not-a-number"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
