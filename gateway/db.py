"""Async Postgres connection pool and schema bootstrap for Gateway."""

from __future__ import annotations

import pathlib

import asyncpg


class DatabaseManager:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None

    async def connect(self) -> asyncpg.Pool:
        if self._pool is None:
            self._pool = await asyncpg.create_pool(self._dsn, min_size=1, max_size=10)
            await self.ensure_schema()
        return self._pool

    async def ensure_schema(self) -> None:
        if self._pool is None:
            return
        schema_path = pathlib.Path(__file__).resolve().parent.parent / "core" / "schema.sql"
        if schema_path.exists():
            sql = schema_path.read_text(encoding="utf-8")
            async with self._pool.acquire() as conn:
                await conn.execute(sql)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    @property
    def pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("Database pool not initialized")
        return self._pool
