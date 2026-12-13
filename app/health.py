from __future__ import annotations

import asyncio
import logging

import asyncpg
import redis.asyncio as aioredis
from neo4j import AsyncGraphDatabase

from app.settings import Settings

logger = logging.getLogger(__name__)


async def _check_postgres(settings: Settings, timeout: float) -> str:
    connection = await asyncio.wait_for(
        asyncpg.connect(dsn=settings.database_url), timeout=timeout
    )
    try:
        await asyncio.wait_for(connection.fetchval("SELECT 1"), timeout=timeout)
    finally:
        await connection.close()
    return "ok"


async def _check_neo4j(settings: Settings, timeout: float) -> str:
    driver = AsyncGraphDatabase.driver(
        settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password)
    )
    try:
        await asyncio.wait_for(driver.verify_connectivity(), timeout=timeout)
    finally:
        await driver.close()
    return "ok"


async def _check_redis(settings: Settings, timeout: float) -> str:
    client = aioredis.from_url(settings.redis_url)
    try:
        await asyncio.wait_for(client.ping(), timeout=timeout)
    finally:
        await client.aclose()
    return "ok"


async def _safe_check(name: str, coro, timeout: float) -> str:
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except Exception:  # noqa: BLE001 - any failure means the dependency is unavailable
        logger.warning("dependency_unreachable: %s", name)
        return "unreachable"


async def gather_dependencies(settings: Settings) -> dict[str, str]:
    """Check each dependency concurrently and report its status."""

    timeout = settings.health_check_timeout_seconds
    postgres, neo4j, redis_status = await asyncio.gather(
        _safe_check("postgres", _check_postgres(settings, timeout), timeout),
        _safe_check("neo4j", _check_neo4j(settings, timeout), timeout),
        _safe_check("redis", _check_redis(settings, timeout), timeout),
    )
    return {"postgres": postgres, "neo4j": neo4j, "redis": redis_status}
