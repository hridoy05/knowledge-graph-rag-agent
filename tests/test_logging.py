from __future__ import annotations

import json
import logging

from app.logging import JsonFormatter


def test_formatter_emits_valid_json_with_request_fields() -> None:
    record = logging.LogRecord(
        name="app.request",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request_completed",
        args=(),
        exc_info=None,
    )
    record.request_id = "abc123"
    record.method = "GET"
    record.path = "/api/v1/health/live"
    record.status_code = 200
    record.duration_ms = 1.25

    payload = json.loads(JsonFormatter().format(record))

    assert payload["level"] == "INFO"
    assert payload["message"] == "request_completed"
    assert payload["request_id"] == "abc123"
    assert payload["status_code"] == 200
    assert "timestamp" in payload


def test_request_carries_request_id_header(client) -> None:
    response = client.get("/api/v1/health/live", headers={"x-request-id": "trace-1"})

    assert response.headers["x-request-id"] == "trace-1"
