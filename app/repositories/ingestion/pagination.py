from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func

from app.models import Document


def encode_cursor(sort: str, value: str | datetime, document_id: UUID) -> str:
    raw_value = value.isoformat() if isinstance(value, datetime) else value
    payload = json.dumps(
        {"sort": sort, "value": raw_value, "id": str(document_id)},
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_cursor(cursor: str, *, expected_sort: str | None = None) -> tuple[str, str, UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
        sort = payload["sort"]
        value = payload["value"]
        document_id = UUID(payload["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid pagination cursor") from exc
    if not isinstance(sort, str) or not isinstance(value, str):
        raise ValueError("Invalid pagination cursor")
    if expected_sort is not None and sort != expected_sort:
        raise ValueError("Pagination cursor does not match sort")
    return sort, value, document_id


def encode_after_cursor(after: int) -> str:
    payload = json.dumps({"after": after}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_after_cursor(cursor: str) -> int:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
        after = payload["after"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid pagination cursor") from exc
    if isinstance(after, bool) or not isinstance(after, int) or after < 0:
        raise ValueError("Invalid pagination cursor")
    return after


def parse_sort_value(sort: str, value: str) -> datetime | str:
    if sort.startswith("uploaded_"):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Invalid pagination cursor") from exc
        if parsed.tzinfo is None:
            raise ValueError("Invalid pagination cursor")
        return parsed
    return value


def sort_value_for_document(sort: str, document: Document) -> str | datetime:
    if sort.startswith("uploaded_"):
        return document.created_at
    return document.filename.lower()


def sort_column(sort: str) -> Any:
    if sort.startswith("uploaded_"):
        return Document.created_at
    return func.lower(Document.filename)
