"""Declarative tenant spec loader for the Core Orchestrator."""

from __future__ import annotations

import pathlib
from typing import Any

import yaml
from pydantic import BaseModel, Field


class ReadPlanStep(BaseModel):
    result_key: str
    tool_name: str
    when: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class ProposedActionSpec(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class PolicyRule(BaseModel):
    id: str
    description: str
    condition: str
    action: str  # "BLOCK", "REQUIRE_HITL", "AUTO_APPROVE"
    priority: int = 100
    reason_template: str | None = None
    proposed_action: ProposedActionSpec | None = None


class ExtractionFieldSpec(BaseModel):
    field: str
    keys: list[str] = Field(default_factory=list)
    regex: str | None = None
    type: str = "string"  # "string", "float", "bool"
    default: Any = ""
    aliases: dict[str, str] = Field(default_factory=dict)
    ocr_fix_digits: bool = False


class PolicySpec(BaseModel):
    untrusted_text_fields: list[str] = Field(
        default_factory=lambda: ["notes", "raw_text", "description", "body", "message"]
    )
    extraction: list[ExtractionFieldSpec] = Field(default_factory=list)
    read_plan: list[ReadPlanStep] = Field(default_factory=list)
    derived_fields: dict[str, str] = Field(default_factory=dict)
    rules: list[PolicyRule] = Field(default_factory=list)
    default_action: str = "REQUIRE_HITL"
    default_reason: str = "No auto-approval policy matched; human review required"
    default_proposed_action: ProposedActionSpec | None = None


class PromptSpec(BaseModel):
    system_prompt: str = ""
    untrusted_delimiter_start: str = "<UNTRUSTED_INPUT>"
    untrusted_delimiter_end: str = "</UNTRUSTED_INPUT>"
    required_citation_fields: list[str] = Field(default_factory=list)


class TenantSpecBundle(BaseModel):
    tenant_id: str
    display_name: str
    domain: str
    policy: PolicySpec
    prompts: PromptSpec


class TenantSpecLoader:
    """Loads all tenants declaratively from TENANTS_DIR with zero tenant-specific Python code."""

    def __init__(self, tenants_dir: str | pathlib.Path) -> None:
        self.tenants_dir = pathlib.Path(tenants_dir)
        self.bundles: dict[str, TenantSpecBundle] = {}
        self.reload()

    def reload(self) -> None:
        self.bundles.clear()
        if not self.tenants_dir.exists():
            return
        for child in sorted(self.tenants_dir.iterdir()):
            if not child.is_dir():
                continue
            tenant_yaml = child / "tenant.yaml"
            policy_yaml = child / "policy.yaml"
            prompts_yaml = child / "prompts.yaml"
            if not (tenant_yaml.exists() and policy_yaml.exists() and prompts_yaml.exists()):
                continue

            raw_tenant = yaml.safe_load(tenant_yaml.read_text(encoding="utf-8")) or {}
            raw_policy = yaml.safe_load(policy_yaml.read_text(encoding="utf-8")) or {}
            raw_prompts = yaml.safe_load(prompts_yaml.read_text(encoding="utf-8")) or {}

            policy = PolicySpec.model_validate(raw_policy)
            policy.rules.sort(key=lambda r: r.priority)
            prompts = PromptSpec.model_validate(raw_prompts)
            bundle = TenantSpecBundle(
                tenant_id=raw_tenant["tenant_id"],
                display_name=raw_tenant.get("display_name", raw_tenant["tenant_id"]),
                domain=raw_tenant.get("domain", "general"),
                policy=policy,
                prompts=prompts,
            )
            self.bundles[bundle.tenant_id] = bundle

    def get(self, tenant_id: str) -> TenantSpecBundle | None:
        return self.bundles.get(tenant_id)
