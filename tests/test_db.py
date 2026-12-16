from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.db import get_session
from app.main import create_app
from app.settings import Settings


def test_create_app_wires_engine_and_session_factory(settings: Settings) -> None:
    app = create_app(settings)

    assert isinstance(app.state.engine, AsyncEngine)
    assert isinstance(app.state.session_factory, async_sessionmaker)


async def test_get_session_yields_from_app_session_factory() -> None:
    @asynccontextmanager
    async def fake_session():
        yield "session"

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(session_factory=fake_session))
    )

    sessions = get_session(cast(Any, request))
    assert await anext(sessions) == "session"
    await sessions.aclose()
