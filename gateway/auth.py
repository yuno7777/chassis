"""OAuth 2.1 / RS256 JWT issuance, JWKS, and strict tenant-claim verification."""

from __future__ import annotations

import base64
import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from gateway.registry import TenantToolRegistry, tool_matches_patterns

bearer_scheme = HTTPBearer(auto_error=False)


class TokenClaims(BaseModel):
    iss: str
    aud: str
    sub: str
    tenant_id: str
    role: str
    allowed_tools: list[str]
    iat: int
    exp: int
    jti: str


def _b64url_uint(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class OAuthKeyManager:
    """Generates an RS256 keypair, publishes JWKS, and mints/verifies scoped JWTs."""

    def __init__(self, issuer: str, audience: str, ttl_seconds: int = 3600) -> None:
        self.issuer = issuer
        self.audience = audience
        self.ttl_seconds = ttl_seconds
        self.kid = f"chassis-rs256-{uuid.uuid4().hex[:12]}"
        self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._public_key = self._private_key.public_key()

    def jwks(self) -> dict[str, Any]:
        pub_nums = self._public_key.public_numbers()
        return {
            "keys": [
                {
                    "kty": "RSA",
                    "use": "sig",
                    "alg": "RS256",
                    "kid": self.kid,
                    "n": _b64url_uint(pub_nums.n),
                    "e": _b64url_uint(pub_nums.e),
                }
            ]
        }

    def issue_token(
        self,
        *,
        registry: TenantToolRegistry,
        client_id: str,
        tenant_id: str,
        role: str,
        allowed_tools: list[str] | None = None,
    ) -> tuple[str, TokenClaims]:
        if registry.get_tenant(tenant_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown tenant_id '{tenant_id}'",
            )
        if role not in {"operator", "approver", "auditor", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported role '{role}'",
            )

        role_scopes = registry.resolve_role_tools(tenant_id, role)
        if allowed_tools is None:
            granted_tools = role_scopes
        else:
            # Every explicitly requested tool must be within the tenant's declared role scopes
            for requested in allowed_tools:
                if not tool_matches_patterns(requested, role_scopes):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Requested tool '{requested}' exceeds role '{role}' scopes",
                    )
            granted_tools = list(allowed_tools)

        now = int(time.time())
        claims = TokenClaims(
            iss=self.issuer,
            aud=self.audience,
            sub=f"{client_id}@{tenant_id}",
            tenant_id=tenant_id,
            role=role,
            allowed_tools=granted_tools,
            iat=now,
            exp=now + self.ttl_seconds,
            jti=uuid.uuid4().hex,
        )
        token = jwt.encode(
            claims.model_dump(),
            self._private_key,
            algorithm="RS256",
            headers={"kid": self.kid},
        )
        return token, claims

    def verify_token(self, token: str) -> TokenClaims:
        try:
            payload = jwt.decode(
                token,
                self._public_key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
            )
            return TokenClaims.model_validate(payload)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid or expired JWT: {exc}",
            ) from exc


def make_tenant_jwt_dependency(key_manager_getter: Any):
    """Build a FastAPI dependency that validates JWT and blocks X-Tenant-Id spoofing."""

    async def require_tenant_jwt(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> TokenClaims:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer token",
            )
        km: OAuthKeyManager = key_manager_getter()
        claims = km.verify_token(credentials.credentials)

        # Reject header or query-param tenant spoofing
        header_tenant = request.headers.get("X-Tenant-Id")
        if header_tenant and header_tenant != claims.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant header mismatch with JWT tenant_id",
            )
        query_tenant = request.query_params.get("tenant_id")
        if query_tenant and query_tenant != claims.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant query parameter mismatch with JWT tenant_id",
            )
        return claims

    return require_tenant_jwt
