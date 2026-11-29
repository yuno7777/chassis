"""Immutable hash-chained RBAC audit log backed by Postgres."""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import uuid
from typing import Any

import asyncpg

GENESIS_HASH = "0" * 64


def compute_entry_hash(
    *,
    prev_hash: str,
    tenant_id: str,
    actor_sub: str,
    tool_name: str,
    decision: str,
    pii_redactions: list[dict[str, Any]],
    created_at_iso: str,
) -> str:
    canonical_redactions = json.dumps(pii_redactions, sort_keys=True, separators=(",", ":"))
    material = "|".join(
        [
            prev_hash,
            tenant_id,
            actor_sub,
            tool_name,
            decision,
            canonical_redactions,
            created_at_iso,
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class AuditLogger:
    """Append-only SHA-256 hash-chained audit logger scoped per tenant."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock_for(self, tenant_id: str) -> asyncio.Lock:
        if tenant_id not in self._locks:
            self._locks[tenant_id] = asyncio.Lock()
        return self._locks[tenant_id]

    async def append(
        self,
        pool: asyncpg.Pool,
        *,
        tenant_id: str,
        actor_sub: str,
        actor_role: str,
        tool_name: str,
        decision: str,
        workflow_id: str | None = None,
        idempotency_key: str | None = None,
        pii_redactions: list[dict[str, Any]] | None = None,
        latency_ms: int = 0,
        cost_usd: float = 0.0,
    ) -> dict[str, Any]:
        redactions = pii_redactions or []
        wf_uuid = None
        if workflow_id:
            try:
                wf_uuid = uuid.UUID(str(workflow_id))
            except ValueError:
                wf_uuid = None

        async with self._lock_for(tenant_id):
            async with pool.acquire() as conn:
                async with conn.transaction():
                    # Serialize per-tenant hash chain across multiple workers using pg_advisory_xact_lock
                    lock_key = int(hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()[:15], 16)
                    await conn.execute("SELECT pg_advisory_xact_lock($1)", lock_key)

                    prev_row = await conn.fetchrow(
                        """
                        SELECT entry_hash
                        FROM audit_logs
                        WHERE tenant_id = $1
                        ORDER BY audit_id DESC
                        LIMIT 1
                        """,
                        tenant_id,
                    )
                    prev_hash = prev_row["entry_hash"] if prev_row else GENESIS_HASH
                    created_at = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
                    created_at_iso = created_at.isoformat()

                    entry_hash = compute_entry_hash(
                        prev_hash=prev_hash,
                        tenant_id=tenant_id,
                        actor_sub=actor_sub,
                        tool_name=tool_name,
                        decision=decision,
                        pii_redactions=redactions,
                        created_at_iso=created_at_iso,
                    )

                    row = await conn.fetchrow(
                        """
                        INSERT INTO audit_logs (
                            tenant_id, actor_sub, actor_role, workflow_id, tool_name,
                            idempotency_key, decision, pii_redactions, latency_ms, cost_usd,
                            prev_hash, entry_hash, created_at
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $10, $11, $12, $13)
                        RETURNING audit_id, created_at
                        """,
                        tenant_id,
                        actor_sub,
                        actor_role,
                        wf_uuid,
                        tool_name,
                        idempotency_key,
                        decision,
                        json.dumps(redactions),
                        latency_ms,
                        cost_usd,
                        prev_hash,
                        entry_hash,
                        created_at,
                    )

                    return {
                        "audit_id": row["audit_id"],
                        "tenant_id": tenant_id,
                        "entry_hash": entry_hash,
                        "prev_hash": prev_hash,
                        "created_at": created_at_iso,
                    }

    async def list_logs(
        self,
        pool: asyncpg.Pool,
        *,
        tenant_id: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT audit_id, tenant_id, actor_sub, actor_role, workflow_id, tool_name,
                       idempotency_key, decision, pii_redactions, latency_ms, cost_usd,
                       prev_hash, entry_hash, created_at
                FROM audit_logs
                WHERE tenant_id = $1
                ORDER BY audit_id DESC
                LIMIT $2
                """,
                tenant_id,
                limit,
            )
            results: list[dict[str, Any]] = []
            for r in rows:
                redactions = r["pii_redactions"]
                if isinstance(redactions, str):
                    redactions = json.loads(redactions)
                results.append(
                    {
                        "audit_id": r["audit_id"],
                        "tenant_id": r["tenant_id"],
                        "actor_sub": r["actor_sub"],
                        "actor_role": r["actor_role"],
                        "workflow_id": str(r["workflow_id"]) if r["workflow_id"] else None,
                        "tool_name": r["tool_name"],
                        "idempotency_key": r["idempotency_key"],
                        "decision": r["decision"],
                        "pii_redactions": redactions,
                        "latency_ms": r["latency_ms"],
                        "cost_usd": float(r["cost_usd"]),
                        "prev_hash": r["prev_hash"],
                        "entry_hash": r["entry_hash"],
                        "created_at": r["created_at"].astimezone(datetime.UTC).replace(microsecond=0).isoformat(),
                    }
                )
            return results

    async def verify_chain(self, pool: asyncpg.Pool, *, tenant_id: str) -> dict[str, Any]:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT audit_id, tenant_id, actor_sub, tool_name, decision,
                       pii_redactions, prev_hash, entry_hash, created_at
                FROM audit_logs
                WHERE tenant_id = $1
                ORDER BY audit_id ASC
                """,
                tenant_id,
            )

        expected_prev = GENESIS_HASH
        for row in rows:
            redactions = row["pii_redactions"]
            if isinstance(redactions, str):
                redactions = json.loads(redactions)
            created_iso = row["created_at"].astimezone(datetime.UTC).replace(microsecond=0).isoformat()
            recomputed = compute_entry_hash(
                prev_hash=row["prev_hash"],
                tenant_id=row["tenant_id"],
                actor_sub=row["actor_sub"],
                tool_name=row["tool_name"],
                decision=row["decision"],
                pii_redactions=redactions,
                created_at_iso=created_iso,
            )
            if row["prev_hash"] != expected_prev or row["entry_hash"] != recomputed:
                return {
                    "tenant_id": tenant_id,
                    "verified": False,
                    "entries_checked": len(rows),
                    "broken_at_audit_id": row["audit_id"],
                }
            expected_prev = row["entry_hash"]

        return {
            "tenant_id": tenant_id,
            "verified": True,
            "entries_checked": len(rows),
            "head_hash": expected_prev,
        }
