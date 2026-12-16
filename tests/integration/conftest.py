from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db import create_engine
from app.settings import Settings, get_settings

ROOT = Path(__file__).resolve().parents[2]
INTEGRATION_ENABLED = os.getenv("RUN_INTEGRATION_TESTS") == "1"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    _ = config
    if INTEGRATION_ENABLED:
        return
    integration_dir = Path(__file__).resolve().parent
    skip = pytest.mark.skip(
        reason="Integration tests require RUN_INTEGRATION_TESTS=1 and compose services"
    )
    for item in items:
        if Path(item.path).resolve().is_relative_to(integration_dir):
            item.add_marker(skip)


@pytest.fixture(scope="session")
def integration_settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def migrated_database(integration_settings: Settings) -> None:
    _ = integration_settings
    if not INTEGRATION_ENABLED:
        return
    from alembic.config import Config

    from alembic import command

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")


@pytest.fixture
async def db_engine(integration_settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(integration_settings)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def clean_database(db_engine: AsyncEngine) -> AsyncIterator[None]:
    async def truncate() -> None:
        async with db_engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE documents, ingestion_jobs, "
                    "document_pages, chunks CASCADE"
                )
            )

    await truncate()
    yield
    await truncate()
