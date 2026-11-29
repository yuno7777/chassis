"""Tenant-isolated OpenAPI-to-MCP tool registry loaded declaratively from YAML."""

from __future__ import annotations

import fnmatch
import pathlib
from typing import Any

import yaml
from pydantic import BaseModel, Field


class RateLimitConfig(BaseModel):
    requests_per_minute: int = 60
    burst: int = 15


class PiiPolicyConfig(BaseModel):
    redact_ssn: bool = True
    redact_credit_card: bool = True
    redact_secrets: bool = True
    redact_phones: bool = True
    redact_emails: bool = False


class TenantConfig(BaseModel):
    tenant_id: str
    display_name: str
    domain: str
    rate_limits: RateLimitConfig = Field(default_factory=RateLimitConfig)
    pii_policy: PiiPolicyConfig = Field(default_factory=PiiPolicyConfig)
    roles: dict[str, list[str]] = Field(default_factory=dict)


class MCPTool(BaseModel):
    name: str
    tenant_id: str
    description: str
    method: str
    base_url: str
    path: str
    mutating: bool = False
    required_roles: list[str] = Field(default_factory=lambda: ["operator", "approver", "admin"])
    input_schema: dict[str, Any] = Field(default_factory=dict)

    def to_mcp_descriptor(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "mutating": self.mutating,
            "required_roles": self.required_roles,
            "inputSchema": self.input_schema,
        }


def tool_matches_patterns(tool_name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(tool_name, pat) for pat in patterns)


class TenantToolRegistry:
    """In-memory tenant-partitioned registry compiled from declarative YAML manifests."""

    def __init__(self, tenants_dir: str | pathlib.Path) -> None:
        self.tenants_dir = pathlib.Path(tenants_dir)
        self.tenants: dict[str, TenantConfig] = {}
        self.registries: dict[str, dict[str, MCPTool]] = {}
        self.reload()

    def reload(self) -> None:
        self.tenants.clear()
        self.registries.clear()
        if not self.tenants_dir.exists():
            return

        for child in sorted(self.tenants_dir.iterdir()):
            if not child.is_dir():
                continue
            tenant_yaml = child / "tenant.yaml"
            tools_yaml = child / "openapi_tools.yaml"
            if not tenant_yaml.exists() or not tools_yaml.exists():
                continue

            raw_tenant = yaml.safe_load(tenant_yaml.read_text(encoding="utf-8")) or {}
            tcfg = TenantConfig.model_validate(raw_tenant)
            self.tenants[tcfg.tenant_id] = tcfg

            raw_tools = yaml.safe_load(tools_yaml.read_text(encoding="utf-8")) or {}
            default_base_url = str(raw_tools.get("base_url", "")).rstrip("/")
            tool_map: dict[str, MCPTool] = {}

            for item in raw_tools.get("tools", []):
                base_url = str(item.get("base_url", default_base_url)).rstrip("/")
                tool = MCPTool(
                    name=item["name"],
                    tenant_id=tcfg.tenant_id,
                    description=item.get("description", ""),
                    method=str(item.get("method", "GET")).upper(),
                    base_url=base_url,
                    path=item["path"],
                    mutating=bool(item.get("mutating", False)),
                    required_roles=list(
                        item.get("required_roles", ["operator", "approver", "admin"])
                    ),
                    input_schema=item.get("parameters", {"type": "object", "properties": {}}),
                )
                tool_map[tool.name] = tool

            self.registries[tcfg.tenant_id] = tool_map

    def get_tenant(self, tenant_id: str) -> TenantConfig | None:
        return self.tenants.get(tenant_id)

    def get_tool(self, tenant_id: str, tool_name: str) -> MCPTool | None:
        return self.registries.get(tenant_id, {}).get(tool_name)

    def list_tools_for_claims(self, tenant_id: str, allowed_tools: list[str]) -> list[MCPTool]:
        tenant_tools = self.registries.get(tenant_id, {})
        return [
            tool
            for name, tool in tenant_tools.items()
            if tool_matches_patterns(name, allowed_tools)
        ]

    def resolve_role_tools(self, tenant_id: str, role: str) -> list[str]:
        tcfg = self.tenants.get(tenant_id)
        if tcfg is None:
            return []
        if role == "admin":
            return ["*"]
        return list(tcfg.roles.get(role, []))
