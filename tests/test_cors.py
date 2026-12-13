from __future__ import annotations

from fastapi.testclient import TestClient

PREFLIGHT_HEADERS = {
    "Access-Control-Request-Method": "GET",
    "Access-Control-Request-Headers": "x-request-id",
}


def test_allowed_origin_is_returned(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health/live",
        headers={"Origin": "http://localhost:3000", **PREFLIGHT_HEADERS},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_rejected_origin_has_no_allow_origin_header(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health/live",
        headers={"Origin": "http://evil.example", **PREFLIGHT_HEADERS},
    )

    assert "access-control-allow-origin" not in response.headers
