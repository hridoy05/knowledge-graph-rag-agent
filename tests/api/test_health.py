from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.api.v1 import health as health_module


def _stub_dependencies(dependencies: dict[str, str]):
    async def fake(_: Any) -> dict[str, str]:
        return dependencies

    return fake


def test_liveness_returns_ok_without_dependencies(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0"}


def test_readiness_ok_when_all_dependencies_reachable(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(
        health_module,
        "gather_dependencies",
        _stub_dependencies({"postgres": "ok", "neo4j": "ok", "redis": "ok"}),
    )

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["dependencies"] == {"postgres": "ok", "neo4j": "ok", "redis": "ok"}


def test_readiness_degraded_identifies_unreachable_dependency(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(
        health_module,
        "gather_dependencies",
        _stub_dependencies({"postgres": "ok", "neo4j": "unreachable", "redis": "ok"}),
    )

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["dependencies"]["neo4j"] == "unreachable"


def test_readiness_degraded_when_every_dependency_unreachable(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(
        health_module,
        "gather_dependencies",
        _stub_dependencies(
            {"postgres": "unreachable", "neo4j": "unreachable", "redis": "unreachable"}
        ),
    )

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
