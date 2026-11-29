"""Idempotency store for mutating MCP tool invocations."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import asyncpg


def compute_request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyStore:
    """Postgres-backed idempotency lookup and persistence."""

    async def lookup(
        self,
        pool: asyncpg.Pool,
        *,
        tenant_id: str,
        tool_name: str,
        idempotency_key: str,
    ) -> dict[str, Any] | None:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT request_hash, response_status, response_body
                FROM idempotency_records
                WHERE tenant_id = $1 AND tool_name = $2 AND idempotency_key = $3
                """,
                tenant_id,
                tool_name,
                idempotency_key,
            )
            if row is None:
                return None
            body = row["response_body"]
            if isinstance(body, str):
                body = json.loads(body)
            return {
                "request_hash": row["request_hash"],
                "response_status": row["response_status"],
                "response_body": body,
            }

    async def save(
        self,
        pool: asyncpg.Pool,
        *,
        tenant_id: str,
        tool_name: str,
        idempotency_key: str,
        request_hash: str,
        response_status: int,
        response_body: Any,
    ) -> None:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO idempotency_records
                    (tenant_id, tool_name, idempotency_key, request_hash, response_status, response_body)
                VALUES ($1, $2, $3, $4, $5, $6::jsonb)
                ON CONFLICT (tenant_id, tool_name, idempotency_key) DO NOTHING
                """,
                tenant_id,
                tool_name,
                idempotency_key,
                request_hash,
                response_status,
                json.dumps(response_body, default=str),
            )
