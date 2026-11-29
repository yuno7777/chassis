"""Configuration for the Chassis Durable Orchestrator-Worker Engine."""

from __future__ import annotations

import pathlib

from pydantic_settings import BaseSettings, SettingsConfigDict


class CoreSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://chassis:chassis@localhost:5432/chassis"
    gateway_base_url: str = "http://localhost:8001"
    model_gateway_mode: str = "offline"  # "offline" or "loom"
    loom_base_url: str = "http://loom-proxy:8080/v1"
    loom_api_key: str = "not-required-in-offline-mode"
    loom_default_model: str = "chassis-router-compact"
    otel_exporter_otlp_endpoint: str = ""
    jwt_issuer: str = "https://chassis.local/oauth"
    jwt_audience: str = "chassis-mcp-gateway"
    tenants_dir: str = str(pathlib.Path(__file__).resolve().parent.parent / "tenants")
    trace_jsonl_path: str = str(
        pathlib.Path(__file__).resolve().parent.parent
        / "docs"
        / "_measured"
        / "traces"
        / "runtime_spans.jsonl"
    )

    @property
    def asyncpg_dsn(self) -> str:
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://")


settings = CoreSettings()
