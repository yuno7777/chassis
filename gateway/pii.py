"""Bidirectional PII redaction filter for MCP tool arguments and responses."""

from __future__ import annotations

import re
from typing import Any

from gateway.registry import PiiPolicyConfig

SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
SECRET_RE = re.compile(r"(?:\bsk-[A-Za-z0-9_-]{16,}\b|\bBearer\s+[A-Za-z0-9._-]{20,}\b)")
CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
PHONE_RE = re.compile(r"\b(?:\+1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}\b")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def _passes_luhn(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _redact_string(
    text: str,
    field_path: str,
    policy: PiiPolicyConfig,
    events: list[dict[str, Any]],
) -> str:
    result = text

    if policy.redact_secrets:
        result, count = SECRET_RE.subn("[REDACTED_SECRET]", result)
        if count:
            events.append({"field": field_path, "pii_type": "SECRET", "count": count})

    if policy.redact_ssn:
        result, count = SSN_RE.subn("[REDACTED_SSN]", result)
        if count:
            events.append({"field": field_path, "pii_type": "SSN", "count": count})

    if policy.redact_credit_card:
        cc_count = 0

        def _replace_cc(match: re.Match[str]) -> str:
            nonlocal cc_count
            raw = match.group(0)
            digits = re.sub(r"[^0-9]", "", raw)
            if _passes_luhn(digits):
                cc_count += 1
                return "[REDACTED_CREDIT_CARD]"
            return raw

        result = CARD_CANDIDATE_RE.sub(_replace_cc, result)
        if cc_count:
            events.append({"field": field_path, "pii_type": "CREDIT_CARD", "count": cc_count})

    if policy.redact_phones:
        result, count = PHONE_RE.subn("[REDACTED_PHONE]", result)
        if count:
            events.append({"field": field_path, "pii_type": "PHONE", "count": count})

    if policy.redact_emails:
        result, count = EMAIL_RE.subn("[REDACTED_EMAIL]", result)
        if count:
            events.append({"field": field_path, "pii_type": "EMAIL", "count": count})

    return result


def redact_payload(
    payload: Any,
    policy: PiiPolicyConfig,
    prefix: str = "$",
) -> tuple[Any, list[dict[str, Any]]]:
    """Recursively redact PII from a JSON-compatible payload without storing raw PII."""
    events: list[dict[str, Any]] = []

    def _walk(node: Any, path: str) -> Any:
        if isinstance(node, str):
            return _redact_string(node, path, policy, events)
        if isinstance(node, list):
            return [_walk(item, f"{path}[{i}]") for i, item in enumerate(node)]
        if isinstance(node, dict):
            return {k: _walk(v, f"{path}.{k}") for k, v in node.items()}
        return node

    sanitized = _walk(payload, prefix)
    return sanitized, events
