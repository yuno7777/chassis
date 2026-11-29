"""Chassis Core Durable Orchestrator FastAPI Application."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import httpx
import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.algorithms import RSAAlgorithm
from pydantic import BaseModel, Field

from core.config import CoreSettings
from core.engine import DurableWorkflowEngine
from core.model_gateway import ModelGatewayClient
from core.specs import TenantSpecLoader
from core.telemetry import ChassisTelemetry
from gateway.db import DatabaseManager

bearer_scheme = HTTPBearer(auto_error=False)


class RunWorkflowRequest(BaseModel):
    workflow_type: str = Field(default="triage")
    input_payload: dict[str, Any] = Field(default_factory=dict)
    harness_version: str = Field(default="v3_strict_guardrails")


class DecisionRequest(BaseModel):
    decision: str = Field(..., description="APPROVE or REJECT")
    comment: str = Field(default="")


class JwksVerifier:
    """Verifies Gateway RS256 JWTs via /.well-known/jwks.json with auto-refresh."""

    def __init__(self, gateway_base_url: str, issuer: str, audience: str) -> None:
        self.gateway_base_url = gateway_base_url.rstrip("/")
        self.issuer = issuer
        self.audience = audience
        self._keys: dict[str, Any] = {}

    async def _refresh_keys(self, client: httpx.AsyncClient) -> None:
        resp = await client.get(f"{self.gateway_base_url}/.well-known/jwks.json")
        resp.raise_for_status()
        jwks = resp.json()
        new_keys: dict[str, Any] = {}
        for jwk_dict in jwks.get("keys", []):
            kid = jwk_dict.get("kid")
            if kid:
                new_keys[kid] = RSAAlgorithm.from_jwk(json.dumps(jwk_dict))
        self._keys = new_keys

    async def verify(self, token: str, client: httpx.AsyncClient) -> dict[str, Any]:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Malformed JWT header: {exc}",
            ) from exc

        kid = header.get("kid")
        if not kid or kid not in self._keys:
            try:
                await self._refresh_keys(client)
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Unable to fetch JWKS from gateway: {exc}",
                ) from exc

        pub_key = self._keys.get(kid)
        if pub_key is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unknown JWT signing key",
            )

        try:
            return jwt.decode(
                token,
                pub_key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid JWT: {exc}",
            ) from exc


def create_app(custom_settings: CoreSettings | None = None) -> FastAPI:
    cfg = custom_settings or CoreSettings()
    db_manager = DatabaseManager(cfg.asyncpg_dsn)
    spec_loader = TenantSpecLoader(cfg.tenants_dir)
    model_gateway = ModelGatewayClient(
        mode=cfg.model_gateway_mode,
        loom_base_url=cfg.loom_base_url,
        loom_api_key=cfg.loom_api_key,
        default_model=cfg.loom_default_model,
    )
    telemetry = ChassisTelemetry(cfg.otel_exporter_otlp_endpoint, cfg.trace_jsonl_path)
    jwks_verifier = JwksVerifier(cfg.gateway_base_url, cfg.jwt_issuer, cfg.jwt_audience)
    holder: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        pool = await db_manager.connect()
        spec_loader.reload()
        client = httpx.AsyncClient(timeout=20.0)
        holder["client"] = client
        holder["engine"] = DurableWorkflowEngine(
            pool=pool,
            spec_loader=spec_loader,
            model_gateway=model_gateway,
            telemetry=telemetry,
            gateway_base_url=cfg.gateway_base_url,
            http_client=client,
        )
        try:
            yield
        finally:
            await client.aclose()
            await db_manager.close()

    app = FastAPI(
        title="Chassis Durable Orchestrator-Worker Engine",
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

    async def require_jwt(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> tuple[dict[str, Any], str]:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer token",
            )
        claims = await jwks_verifier.verify(credentials.credentials, holder["client"])
        hdr_tenant = request.headers.get("X-Tenant-Id")
        if hdr_tenant and hdr_tenant != claims["tenant_id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant header mismatch with JWT tenant_id",
            )
        return claims, credentials.credentials

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "core",
            "model_gateway_mode": cfg.model_gateway_mode,
            "tenants_loaded": sorted(spec_loader.bundles.keys()),
        }

    @app.post("/workflows/run")
    async def run_workflow(
        req: RunWorkflowRequest,
        auth: tuple[dict[str, Any], str] = Depends(require_jwt),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        claims, raw_token = auth
        engine: DurableWorkflowEngine = holder["engine"]
        try:
            return await engine.run_workflow(
                tenant_id=claims["tenant_id"],
                bearer_token=raw_token,
                workflow_type=req.workflow_type,
                input_payload=req.input_payload,
                harness_version=req.harness_version,
                external_idempotency_key=idempotency_key,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.get("/workflows")
    async def list_workflows(
        limit: int = 50,
        auth: tuple[dict[str, Any], str] = Depends(require_jwt),
    ) -> dict[str, Any]:
        claims, _ = auth
        engine: DurableWorkflowEngine = holder["engine"]
        items = await engine.list_workflows(
            tenant_id=claims["tenant_id"],
            limit=min(max(limit, 1), 200),
        )
        return {"tenant_id": claims["tenant_id"], "workflows": items}

    @app.get("/workflows/{workflow_id}")
    async def get_workflow(
        workflow_id: str,
        auth: tuple[dict[str, Any], str] = Depends(require_jwt),
    ) -> dict[str, Any]:
        claims, _ = auth
        engine: DurableWorkflowEngine = holder["engine"]
        try:
            return await engine.get_workflow(
                tenant_id=claims["tenant_id"],
                workflow_id=workflow_id,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.post("/workflows/{workflow_id}/decision")
    async def decide_workflow(
        workflow_id: str,
        req: DecisionRequest,
        auth: tuple[dict[str, Any], str] = Depends(require_jwt),
    ) -> dict[str, Any]:
        claims, raw_token = auth
        if claims.get("role") not in {"approver", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only approver or admin roles may decide HITL requests",
            )
        engine: DurableWorkflowEngine = holder["engine"]
        try:
            return await engine.resume_with_decision(
                tenant_id=claims["tenant_id"],
                workflow_id=workflow_id,
                decision=req.decision,
                comment=req.comment,
                approver_sub=claims["sub"],
                bearer_token=raw_token,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.get("/approvals")
    async def list_approvals(
        status_filter: str | None = None,
        limit: int = 50,
        auth: tuple[dict[str, Any], str] = Depends(require_jwt),
    ) -> dict[str, Any]:
        claims, _ = auth
        engine: DurableWorkflowEngine = holder["engine"]
        items = await engine.list_approvals(
            tenant_id=claims["tenant_id"],
            status_filter=status_filter,
            limit=min(max(limit, 1), 200),
        )
        return {"tenant_id": claims["tenant_id"], "approvals": items}

    return app


app = create_app()
