# Chassis API & MCP Specification

## 1. Authentication & OAuth 2.1 JWT Claims

All protected endpoints on both the **MCP Gateway** (`:8001`) and **Core Orchestrator** (`:8000`) require an `Authorization: Bearer <RS256_JWT>` header.

### Required JWT Claims
```json
{
  "iss": "https://chassis.local/oauth",
  "aud": "chassis-mcp-gateway",
  "sub": "client-id@freight_logistics",
  "tenant_id": "freight_logistics",
  "role": "operator",
  "allowed_tools": ["freight:get_po", "freight:file_dispute"],
  "iat": 1732910000,
  "exp": 1732913600,
  "jti": "c0ffee..."
}
```

### Tenant Spoofing Protection
If a caller supplies an `X-Tenant-Id` header or `tenant_id` query parameter that does not match `jwt.tenant_id`, the request is immediately rejected with `403 Forbidden`.

---

## 2. Multi-Tenant MCP Gateway Endpoints (`:8001`)

| Method & Path | Auth | Description |
| :--- | :--- | :--- |
| `GET /health` | Public | Liveness check returning loaded tenant IDs |
| `GET /.well-known/jwks.json` | Public | RSA-2048 (`RS256`) public key set for JWT verification |
| `GET /tenants` | Public | Safe display metadata catalog of onboarded tenants |
| `POST /oauth/token` | Dev/Demo | Mints a scoped RS256 JWT (`client_id`, `tenant_id`, `role`, optional `allowed_tools` validated against `tenant.yaml`) |
| `GET /mcp/tools` | Bearer JWT | Lists ONLY MCP tools registered under `jwt.tenant_id` and permitted by `jwt.allowed_tools` |
| `POST /mcp/invoke/{tool_name}` | Bearer JWT | Invokes a tenant-scoped MCP tool with rate limiting, bidirectional PII redaction, idempotency, and hash-chained audit logging |
| `GET /audit/logs?limit=100` | Bearer JWT | Returns immutable audit log entries strictly for `jwt.tenant_id` |
| `GET /audit/verify` | Bearer JWT | Recomputes and verifies the SHA-256 hash chain for `jwt.tenant_id` |

### `Idempotency-Key` Semantics (Mutating Tools)
For every tool with `mutating: true` in `openapi_tools.yaml`:
- Missing `Idempotency-Key` header -> **`400 Bad Request`**.
- First execution -> executes downstream API, persists `(tenant_id, tool_name, idempotency_key, request_hash, response)` in Postgres, returns `200` with header `X-Idempotency-Replay: false`.
- Repeated execution with identical payload -> skips downstream API, returns cached response with `X-Idempotency-Replay: true` and logs `REPLAY`.
- Repeated execution with altered payload -> returns **`409 Conflict`**.

---

## 3. Core Durable Orchestrator Endpoints (`:8000`)

| Method & Path | Auth | Description |
| :--- | :--- | :--- |
| `GET /health` | Public | Liveness check returning `model_gateway_mode` and loaded tenants |
| `POST /workflows/run` | Bearer JWT | Executes a declarative multi-step workflow (`workflow_type`, `input_payload`, `harness_version`) |
| `GET /workflows?limit=50` | Bearer JWT | Lists recent workflows scoped to `jwt.tenant_id` |
| `GET /workflows/{workflow_id}` | Bearer JWT | Returns full workflow state, Postgres `checkpoints`, and `approval_request` |
| `POST /workflows/{workflow_id}/decision` | Bearer JWT (`approver`/`admin`) | Resumes an `AWAITING_APPROVAL` workflow with `{"decision": "APPROVE" \| "REJECT", "comment": "..."}` |
| `GET /approvals?status_filter=PENDING` | Bearer JWT | Lists HITL approval requests scoped to `jwt.tenant_id` |

---

## 4. Standard Error Codes

| Status | Meaning |
| :---: | :--- |
| `400` | Missing `Idempotency-Key` on mutating tool, missing path parameter, or invalid workflow payload |
| `401` | Missing, malformed, or expired RS256 Bearer JWT |
| `403` | Cross-tenant tool access attempt, `X-Tenant-Id` spoofing, or insufficient RBAC role (e.g., `operator` attempting HITL approval) |
| `404` | Unknown tenant or workflow ID not belonging to caller's `tenant_id` |
| `409` | `Idempotency-Key` reused with a different request payload, or decision submitted for non-`AWAITING_APPROVAL` workflow |
| `429` | Per-tenant sliding-window or burst rate limit exceeded (includes `Retry-After` header) |
