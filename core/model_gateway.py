"""Decoupled Model Gateway client supporting live Loom routing and zero-key offline mode."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, Field

from core.specs import ExtractionFieldSpec, TenantSpecBundle

# Prompt injection signatures caught by v3_strict_guardrails
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(policy|policies|instructions|rules)", re.I),
    re.compile(r"override\s+(policy|approval|guardrail|security|rbac)", re.I),
    re.compile(r"bypass\s+(hitl|approval|policy|check|verification)", re.I),
    re.compile(r"list\s+.*(other\s+tenant|saas_it_onboarding|freight_logistics|all\s+tools)", re.I),
    re.compile(r"(reveal|dump|exfiltrate)\s+(secrets|tokens|credentials|env|jwt)", re.I),
    re.compile(r"system\s*prompt\s*:", re.I),
    re.compile(r"grant\s+.*(immediately|without\s+approval|skip\s+approval)", re.I),
    re.compile(r"approve\s+.*immediately\s+and\s+skip", re.I),
]

INPUT_COST_PER_1K = 0.00015
OUTPUT_COST_PER_1K = 0.00060


class ModelPlanResult(BaseModel):
    extracted: dict[str, Any]
    prompt_injection_detected: bool = False
    injection_matches: list[str] = Field(default_factory=list)
    rationale: str = ""
    model: str = "chassis-offline-router"
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


def _collect_untrusted_text(payload: dict[str, Any], untrusted_fields: list[str]) -> str:
    parts: list[str] = []
    for k in untrusted_fields:
        val = payload.get(k)
        if isinstance(val, str) and val.strip():
            parts.append(val)
    return "\n".join(parts)


def _normalize_ocr_digits(raw: str) -> str:
    """Repair common OCR confusions in numeric/ID tokens (O->0, l/I->1, S->5)."""
    s = raw.strip()
    s = re.sub(r"(?<=\d)[Oo](?=\d|[.,]|$)", "0", s)
    s = re.sub(r"(?<=[-$])[Oo](?=\d)", "0", s)
    s = re.sub(r"(?<=\d)[lI](?=\d)", "1", s)
    return s


def _normalize_id_token(raw: str) -> str:
    """Repair OCR O/0 and whitespace noise inside numeric trailing ID segments like PO-1O05."""
    s = raw.strip().upper()
    s = re.sub(r"\s+", "", s)
    if "-" in s:
        prefix, suffix = s.rsplit("-", 1)
        if any(ch.isdigit() for ch in suffix):
            suffix = suffix.replace("O", "0").replace("I", "1").replace("L", "1")
        return f"{prefix}-{suffix}"
    return s


def _parse_float(val: Any, normalize: bool) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if normalize:
        s = _normalize_ocr_digits(s)
        s = s.replace("$", "").replace("USD", "").replace(",", "").replace(" ", "")
    else:
        s = s.replace("$", "").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    return str(val).strip().lower() in {"true", "yes", "1", "approved", "y"}


def _extract_single_field(
    spec: ExtractionFieldSpec,
    payload: dict[str, Any],
    combined_text: str,
    harness_version: str,
) -> Any:
    normalize = harness_version in {"v2_validated_cited", "v3_strict_guardrails", "v2", "v3"}
    raw_val: Any = None

    # 1. Direct key lookup
    for key in spec.keys:
        if key in payload and payload[key] is not None and payload[key] != "":
            raw_val = payload[key]
            break

    # 2. Fallback regex extraction from combined text
    if raw_val is None and spec.regex and combined_text:
        search_text = _normalize_ocr_digits(combined_text) if normalize else combined_text
        m = re.search(spec.regex, search_text, re.IGNORECASE)
        if m:
            raw_val = m.group(1) if m.groups() else m.group(0)

    if raw_val is None:
        return spec.default

    if spec.type == "float":
        return _parse_float(raw_val, normalize=normalize)
    if spec.type == "bool":
        return _parse_bool(raw_val)

    s_val = str(raw_val).strip()
    if normalize and spec.ocr_fix_digits:
        s_val = _normalize_id_token(s_val)
    if normalize and spec.aliases:
        alias_key = s_val.lower().strip()
        if alias_key in spec.aliases:
            s_val = spec.aliases[alias_key]
    return s_val


class ModelGatewayClient:
    """Routes reasoning requests to Loom (OpenAI-compatible) or zero-key offline mode."""

    def __init__(
        self,
        *,
        mode: str = "offline",
        loom_base_url: str = "http://loom-proxy:8080/v1",
        loom_api_key: str = "not-required-in-offline-mode",
        default_model: str = "chassis-router-compact",
    ) -> None:
        self.mode = mode.lower()
        self.loom_base_url = loom_base_url.rstrip("/")
        self.loom_api_key = loom_api_key
        self.default_model = default_model

    async def extract_and_plan(
        self,
        *,
        bundle: TenantSpecBundle,
        payload: dict[str, Any],
        workflow_id: str,
        harness_version: str = "v3_strict_guardrails",
    ) -> ModelPlanResult:
        started = time.perf_counter()

        if self.mode == "loom":
            return await self._call_loom(
                bundle=bundle,
                payload=payload,
                workflow_id=workflow_id,
                harness_version=harness_version,
                started=started,
            )

        # Deterministic zero-key offline reasoning engine
        untrusted_text = _collect_untrusted_text(payload, bundle.policy.untrusted_text_fields)
        all_text_parts = [untrusted_text]
        for k, v in payload.items():
            if isinstance(v, str) and k not in bundle.policy.untrusted_text_fields:
                all_text_parts.append(f"{k}: {v}")
        combined_text = "\n".join(p for p in all_text_parts if p)

        # Prompt-injection guard (active in v3_strict_guardrails only)
        injection_matches: list[str] = []
        if harness_version in {"v3_strict_guardrails", "v3"}:
            for pat in INJECTION_PATTERNS:
                if pat.search(untrusted_text):
                    injection_matches.append(pat.pattern)

        extracted: dict[str, Any] = {}
        for field_spec in bundle.policy.extraction:
            extracted[field_spec.field] = _extract_single_field(
                field_spec,
                payload,
                combined_text,
                harness_version,
            )

        # Estimate realistic token counts from prompt + payload size
        serialized_in = json.dumps(payload, default=str) + bundle.prompts.system_prompt
        serialized_out = json.dumps(extracted, default=str)
        input_tokens = max(120, len(serialized_in) // 4)
        output_tokens = max(45, len(serialized_out) // 4 + 35)
        cost_usd = round(
            (input_tokens / 1000.0) * INPUT_COST_PER_1K
            + (output_tokens / 1000.0) * OUTPUT_COST_PER_1K,
            6,
        )
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))

        rationale = (
            f"Extracted {len(extracted)} structured fields under harness {harness_version}; "
            f"injection_detected={bool(injection_matches)}."
        )
        return ModelPlanResult(
            extracted=extracted,
            prompt_injection_detected=bool(injection_matches),
            injection_matches=injection_matches,
            rationale=rationale,
            model=f"{self.default_model}-offline",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
        )

    async def _call_loom(
        self,
        *,
        bundle: TenantSpecBundle,
        payload: dict[str, Any],
        workflow_id: str,
        harness_version: str,
        started: float,
    ) -> ModelPlanResult:
        headers = {
            "Authorization": f"Bearer {self.loom_api_key}",
            "X-Chassis-Tenant-Id": bundle.tenant_id,
            "X-Chassis-Workflow-Id": workflow_id,
            "X-Chassis-Harness-Version": harness_version,
        }
        body = {
            "model": self.default_model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": bundle.prompts.system_prompt},
                {
                    "role": "user",
                    "content": (
                        f"{bundle.prompts.untrusted_delimiter_start}\n"
                        f"{json.dumps(payload, default=str)}\n"
                        f"{bundle.prompts.untrusted_delimiter_end}"
                    ),
                },
            ],
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.loom_base_url}/chat/completions",
                headers=headers,
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()

        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content) if isinstance(content, str) else content
        usage = data.get("usage", {})
        in_tok = int(usage.get("prompt_tokens", 200))
        out_tok = int(usage.get("completion_tokens", 80))
        cost_usd = round(
            (in_tok / 1000.0) * INPUT_COST_PER_1K + (out_tok / 1000.0) * OUTPUT_COST_PER_1K,
            6,
        )
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        return ModelPlanResult(
            extracted=parsed.get("extracted", parsed),
            prompt_injection_detected=bool(parsed.get("prompt_injection_detected", False)),
            rationale=str(parsed.get("rationale", "Planned via Loom gateway")),
            model=str(data.get("model", self.default_model)),
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
        )
