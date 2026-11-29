"""Configuration for the Multi-Tenant MCP Gateway."""

from __future__ import annotations

import pathlib

from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://chassis:chassis@localhost:5432/chassis"
    jwt_issuer: str = "https://chassis.local/oauth"
    jwt_audience: str = "chassis-mcp-gateway"
    jwt_ttl_seconds: int = 3600
    tenants_dir: str = str(pathlib.Path(__file__).resolve().parent.parent / "tenants")
    downstream_timeout_seconds: float = 15.0

    @property
    def asyncpg_dsn(self) -> str:
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://")


settings = GatewaySettings()
