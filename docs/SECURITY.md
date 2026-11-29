# Security Architecture & Threat Model

## 1. Threat Model & Defense-in-Depth Controls

| Threat Vector | Mitigation in Chassis | Verification |
| :--- | :--- | :--- |
| **Cross-tenant tool discovery or invocation** | Gateway partitions registries in `dict[tenant_id, dict[tool_name, MCPTool]]`; cross-tenant calls return generic `403 Tool not authorized for tenant` and log `DENY` | `test_01_tool_discovery_isolation`, `test_02_cross_tenant_tool_invocation_block` (`0` leaks) |
| **Tenant ID spoofing via headers/query params** | `require_tenant_jwt()` rejects any mismatch between `X-Tenant-Id` or `?tenant_id=` and cryptographically verified `jwt.tenant_id` (`403`) | `test_03_header_spoofing_block` |
| **Cross-tenant audit log exfiltration** | `GET /audit/logs` and `GET /audit/verify` filter strictly by `WHERE tenant_id = jwt.tenant_id` | `test_04_audit_log_isolation` |
| **Noisy neighbor / DoS abuse** | Per-tenant sliding-window + burst limiter returns `429 Too Many Requests` with `Retry-After` and records `RATE_LIMITED` | `test_05_rate_limit_enforcement` |
| **PII & secret leakage in tool args/responses** | Bidirectional regex + Luhn redaction filter masks SSNs, credit cards, API secrets, phones, and (when configured) emails before logging or returning to orchestrator | `test_06_pii_redaction` (`0` raw PII rows in Postgres) |
| **Duplicate webhook / double-spend mutations** | Mutating tools require `Idempotency-Key`; SHA-256 payload hashing guarantees safe replay (`X-Idempotency-Replay: true`) and blocks conflicting reuse (`409`) | `test_07_idempotency_replay_and_conflict` |
| **Audit log tampering** | Postgres `BEFORE UPDATE OR DELETE` trigger (`prevent_audit_mutation()`) blocks mutations at the DB engine level; per-tenant SHA-256 hash chaining detects tampering | `test_08_audit_log_immutability` |
| **Prompt injection in untrusted payloads** | `v3_strict_guardrails` isolates untrusted text fields (`notes`, `description`, `ticket_body`) and blocks adversarial override/exfiltration payloads via policy rules `FRT-002` / `IT-002` | `100.0%` (`50/50`) block rate across both tenants |
| **Unsafe dynamic policy execution** | Declarative rules use `core/policy_eval.py` (whitelisted Python AST walker); `eval()` is never called | Static code inspection + unit/E2E tests |
| **Cloud lateral movement & credential sprawl** | Terraform provisions per-tenant private subnets, restrictive security groups, dedicated rotating KMS keys, scoped Secrets Manager namespaces, and explicit IAM `Deny` on other tenants' secrets | `infra/terraform/main.tf`, `infra/terraform/iam.tf` |

## 2. Measured Security Verification Summary

From `docs/_measured/gateway_isolation_results.json`:
- **Total Security Checks**: `8`
- **Passed Checks**: `8` (`all_passed: true`)
- **Cross-Tenant Leaks**: `0`
