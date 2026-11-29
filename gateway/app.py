"""Chassis Multi-Tenant MCP Gateway FastAPI Application."""

from __future__ import annotations

import re
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from gateway.audit import AuditLogger
from gateway.auth import OAuthKeyManager, TokenClaims, make_tenant_jwt_dependency
from gateway.config import GatewaySettings
from gateway.db import DatabaseManager
from gateway.idempotency import IdempotencyStore, compute_request_hash
from gateway.pii import redact_payload
from gateway.ratelimit import PerTenantRateLimiter
from gateway.registry import TenantToolRegistry, tool_matches_patterns

PATH_PARAM_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


class TokenRequest(BaseModel):
    client_id: str = Field(default="chassis-demo-client")
    tenant_id: str
    role: str = Field(default="operator")
    allowed_tools: list[str] | None = None


class ToolInvokeRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    workflow_id: str | None = None


def create_app(
    custom_settings: GatewaySettings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> FastAPI:
    cfg = custom_settings or GatewaySettings()
    db_manager = DatabaseManager(cfg.asyncpg_dsn)
    registry = TenantToolRegistry(cfg.tenants_dir)
    key_manager = OAuthKeyManager(cfg.jwt_issuer, cfg.jwt_audience, cfg.jwt_ttl_seconds)
    rate_limiter = PerTenantRateLimiter()
    idempotency_store = IdempotencyStore()
    audit_logger = AuditLogger()
    owned_client = http_client is None
    client_holder: dict[str, httpx.AsyncClient] = {}
    if http_client is not None:
        client_holder["client"] = http_client

    require_tenant_jwt = make_tenant_jwt_dependency(lambda: key_manager)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await db_manager.connect()
        registry.reload()
        if owned_client:
            client_holder["client"] = httpx.AsyncClient(timeout=cfg.downstream_timeout_seconds)
        try:
            yield
        finally:
            if owned_client and "client" in client_holder:
                await client_holder["client"].aclose()
            await db_manager.close()

    app = FastAPI(
        title="Chassis Multi-Tenant MCP Gateway",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Expose internals on app.state for tests & diagnostics
    app.state.db_manager = db_manager
    app.state.registry = registry
    app.state.key_manager = key_manager
    app.state.rate_limiter = rate_limiter
    app.state.audit_logger = audit_logger

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "gateway",
            "tenants_loaded": sorted(registry.tenants.keys()),
        }

    @app.get("/.well-known/jwks.json")
    async def jwks() -> dict[str, Any]:
        return key_manager.jwks()

    @app.get("/tenants")
    async def list_tenants() -> dict[str, Any]:
        """Public catalog of onboarded tenant display metadata (no secrets or tool URLs)."""
        return {
            "tenants": [
                {
                    "tenant_id": t.tenant_id,
                    "display_name": t.display_name,
                    "domain": t.domain,
                    "roles": sorted(list(t.roles.keys()) + ["admin"]),
                }
                for t in registry.tenants.values()
            ]
        }

    @app.post("/oauth/token")
    async def issue_token(req: TokenRequest) -> dict[str, Any]:
        token, claims = key_manager.issue_token(
            registry=registry,
            client_id=req.client_id,
            tenant_id=req.tenant_id,
            role=req.role,
            allowed_tools=req.allowed_tools,
        )
        return {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": cfg.jwt_ttl_seconds,
            "claims": claims.model_dump(),
        }

    @app.get("/mcp/tools")
    async def list_mcp_tools(claims: TokenClaims = Depends(require_tenant_jwt)) -> dict[str, Any]:
        tools = registry.list_tools_for_claims(claims.tenant_id, claims.allowed_tools)
        return {
            "tenant_id": claims.tenant_id,
            "role": claims.role,
            "tools": [t.to_mcp_descriptor() for t in tools],
        }

    @app.post("/mcp/invoke/{tool_name:path}")
    async def invoke_mcp_tool(
        tool_name: str,
        body: ToolInvokeRequest,
        request: Request,
        response: Response,
        claims: TokenClaims = Depends(require_tenant_jwt),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        started = time.perf_counter()
        tenant_cfg = registry.get_tenant(claims.tenant_id)
        if tenant_cfg is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tool not authorized for tenant",
            )

        # 1. Strict tenant namespace lookup (never reveal existence of other tenants' tools)
        tool = registry.get_tool(claims.tenant_id, tool_name)
        if tool is None or not tool_matches_patterns(tool_name, claims.allowed_tools):
            latency_ms = int((time.perf_counter() - started) * 1000)
            await audit_logger.append(
                db_manager.pool,
                tenant_id=claims.tenant_id,
                actor_sub=claims.sub,
                actor_role=claims.role,
                workflow_id=body.workflow_id,
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                decision="DENY",
                latency_ms=latency_ms,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tool not authorized for tenant",
            )

        if claims.role not in tool.required_roles and claims.role != "admin":
            latency_ms = int((time.perf_counter() - started) * 1000)
            await audit_logger.append(
                db_manager.pool,
                tenant_id=claims.tenant_id,
                actor_sub=claims.sub,
                actor_role=claims.role,
                workflow_id=body.workflow_id,
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                decision="DENY",
                latency_ms=latency_ms,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Role not authorized for tool",
            )

        # 2. Per-tenant rate limit check
        allowed, retry_after = rate_limiter.check_and_consume(
            claims.tenant_id,
            tool_name,
            requests_per_minute=tenant_cfg.rate_limits.requests_per_minute,
            burst=tenant_cfg.rate_limits.burst,
        )
        if not allowed:
            latency_ms = int((time.perf_counter() - started) * 1000)
            await audit_logger.append(
                db_manager.pool,
                tenant_id=claims.tenant_id,
                actor_sub=claims.sub,
                actor_role=claims.role,
                workflow_id=body.workflow_id,
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                decision="RATE_LIMITED",
                latency_ms=latency_ms,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Tenant rate limit exceeded",
                headers={"Retry-After": str(retry_after)},
            )

        # 3. Outbound PII redaction on arguments
        sanitized_args, outbound_redactions = redact_payload(
            body.arguments,
            tenant_cfg.pii_policy,
            prefix="args",
        )

        # 4. Idempotency check for mutating tools
        req_hash: str | None = None
        if tool.mutating:
            if not idempotency_key or not idempotency_key.strip():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Idempotency-Key header is required for mutating tools",
                )
            req_hash = compute_request_hash(sanitized_args)
            cached = await idempotency_store.lookup(
                db_manager.pool,
                tenant_id=claims.tenant_id,
                tool_name=tool.name,
                idempotency_key=idempotency_key,
            )
            if cached is not None:
                if cached["request_hash"] != req_hash:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Idempotency-Key reused with different request payload",
                    )
                latency_ms = int((time.perf_counter() - started) * 1000)
                response.headers["X-Idempotency-Replay"] = "true"
                await audit_logger.append(
                    db_manager.pool,
                    tenant_id=claims.tenant_id,
                    actor_sub=claims.sub,
                    actor_role=claims.role,
                    workflow_id=body.workflow_id,
                    tool_name=tool.name,
                    idempotency_key=idempotency_key,
                    decision="REPLAY",
                    pii_redactions=outbound_redactions,
                    latency_ms=latency_ms,
                )
                return {
                    "tenant_id": claims.tenant_id,
                    "tool_name": tool.name,
                    "replayed": True,
                    "status_code": cached["response_status"],
                    "result": cached["response_body"],
                    "pii_redactions": outbound_redactions,
                }

        # 5. Build downstream URL with path parameter interpolation
        path_params = PATH_PARAM_RE.findall(tool.path)
        rendered_path = tool.path
        remaining_args = dict(sanitized_args)
        for p in path_params:
            if p not in remaining_args:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Missing required path parameter '{p}'",
                )
            rendered_path = rendered_path.replace(f"{{{p}}}", str(remaining_args.pop(p)))

        url = f"{tool.base_url}{rendered_path}"
        client = client_holder["client"]

        try:
            if tool.method == "GET":
                upstream_resp = await client.get(url, params=remaining_args)
            else:
                upstream_resp = await client.request(tool.method, url, json=remaining_args)
        except httpx.HTTPError as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            await audit_logger.append(
                db_manager.pool,
                tenant_id=claims.tenant_id,
                actor_sub=claims.sub,
                actor_role=claims.role,
                workflow_id=body.workflow_id,
                tool_name=tool.name,
                idempotency_key=idempotency_key,
                decision="UPSTREAM_ERROR",
                pii_redactions=outbound_redactions,
                latency_ms=latency_ms,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Downstream tool error: {exc}",
            ) from exc

        try:
            raw_body: Any = upstream_resp.json()
        except ValueError:
            raw_body = {"text": upstream_resp.text}

        # 6. Inbound PII redaction on response
        sanitized_body, inbound_redactions = redact_payload(
            raw_body,
            tenant_cfg.pii_policy,
            prefix="response",
        )
        all_redactions = outbound_redactions + inbound_redactions

        # 7. Persist idempotency record for mutating actions
        if tool.mutating and idempotency_key and req_hash:
            await idempotency_store.save(
                db_manager.pool,
                tenant_id=claims.tenant_id,
                tool_name=tool.name,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                response_status=upstream_resp.status_code,
                response_body=sanitized_body,
            )
            response.headers["X-Idempotency-Replay"] = "false"

        latency_ms = int((time.perf_counter() - started) * 1000)
        await audit_logger.append(
            db_manager.pool,
            tenant_id=claims.tenant_id,
            actor_sub=claims.sub,
            actor_role=claims.role,
            workflow_id=body.workflow_id,
            tool_name=tool.name,
            idempotency_key=idempotency_key,
            decision="ALLOW",
            pii_redactions=all_redactions,
            latency_ms=latency_ms,
        )

        return {
            "tenant_id": claims.tenant_id,
            "tool_name": tool.name,
            "replayed": False,
            "status_code": upstream_resp.status_code,
            "result": sanitized_body,
            "pii_redactions": all_redactions,
        }

    @app.get("/audit/logs")
    async def get_audit_logs(
        limit: int = 100,
        claims: TokenClaims = Depends(require_tenant_jwt),
    ) -> dict[str, Any]:
        logs = await audit_logger.list_logs(
            db_manager.pool,
            tenant_id=claims.tenant_id,
            limit=min(max(limit, 1), 500),
        )
        return {"tenant_id": claims.tenant_id, "logs": logs}

    @app.get("/audit/verify")
    async def verify_audit_chain(
        claims: TokenClaims = Depends(require_tenant_jwt),
    ) -> dict[str, Any]:
        return await audit_logger.verify_chain(db_manager.pool, tenant_id=claims.tenant_id)

    return app


app = create_app()
