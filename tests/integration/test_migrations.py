from __future__ import annotations

import asyncio
from pathlib import Path

from alembic.config import Config

from alembic import command
from app.settings import get_settings

ROOT = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


async def table_names() -> set[str]:
    import asyncpg

    settings = get_settings()
    connection = await asyncpg.connect(settings.database_url)
    try:
        rows = await connection.fetch(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            """
        )
    finally:
        await connection.close()
    return {str(row["table_name"]) for row in rows}


async def extension_names() -> set[str]:
    import asyncpg

    settings = get_settings()
    connection = await asyncpg.connect(settings.database_url)
    try:
        rows = await connection.fetch("SELECT extname FROM pg_extension")
    finally:
        await connection.close()
    return {str(row["extname"]) for row in rows}


def test_migration_upgrades_and_downgrades_all_ingestion_tables() -> None:
    config = alembic_config()
    expected = {"documents", "ingestion_jobs", "document_pages", "chunks"}

    command.downgrade(config, "base")
    assert expected.isdisjoint(asyncio.run(table_names()))

    command.upgrade(config, "head")
    tables = asyncio.run(table_names())
    assert expected.issubset(tables)
    assert "vector" in asyncio.run(extension_names())

    command.downgrade(config, "base")
    assert expected.isdisjoint(asyncio.run(table_names()))

    command.upgrade(config, "head")
    assert expected.issubset(asyncio.run(table_names()))
