# Chassis System Architecture

## 1. Design Thesis

Enterprise AI deployments stall when each customer engagement forks orchestrator code, re-implements authentication, and hardcodes tool schemas. Chassis separates the **reusable control & execution plane** (`core/`, `gateway/`, `infra/terraform/`) from **declarative customer verticals** (`tenants/<tenant_id>/*.yaml`).

```
Incoming Event (Invoice / Jira Webhook)
       │
       ▼
┌───────────────────────────────────────────────────────────────────┐
│  Core Durable Orchestrator (core/, port 8000)                     │
│  INGEST -> PLAN -> EXECUTE_READ_TOOLS -> EVALUATE_POLICY          │
│     -> HITL_GATE (Postgres Checkpoint) -> EXECUTE_WRITE_TOOLS     │
│  • Decoupled Model Gateway (offline | Loom LOOM_BASE_URL)         │
│  • OpenTelemetry gen_ai.* Exporter (Crucible OTLP + JSONL)        │
└───────────────┬───────────────────────────────────┬───────────────┘
                │ RS256 Scoped JWT                  │ Asyncpg Checkpoints
                ▼                                   ▼
┌────────────────────────────────────┐   ┌──────────────────────────┐
│ Multi-Tenant MCP Gateway (8001)    │   │ Postgres 16              │
│ • OAuth 2.1 / JWKS Verification    │   │ • workflows              │
│ • Tenant-Partitioned Tool Registry │   │ • workflow_checkpoints   │
│ • Per-Tenant Sliding Rate Limiter  │   │ • approval_requests      │
│ • Bidirectional PII Redaction      │   │ • idempotency_records    │
│ • Idempotency-Key Enforcement      │   │ • audit_logs (immutable) │
│ • SHA-256 Hash-Chained Audit Log   │   └──────────────────────────┘
└────────┬─────────────────┬─────────┘
         │                 │
         ▼                 ▼
  Tenant A Sandbox   Tenant B Sandbox
  Freight ERP (8101) SaaS IT (8102)
```

## 2. Control Plane vs. Data Plane Boundaries

- **Control Plane (`tenants/<tenant_id>/` + `infra/terraform/`)**: Declarative YAML defines tool endpoints (`openapi_tools.yaml`), safe AST policy rules (`policy.yaml`), role scopes and rate/PII policies (`tenant.yaml`), and prompt templates (`prompts.yaml`). Terraform isolates per-tenant VPC subnets, security groups, KMS keys, Secrets Manager prefixes, and least-privilege IAM roles.
- **Execution Plane (`core/`)**: Runs a 6-node Postgres-checkpointed state machine. Every node transition persists state to `workflow_checkpoints` before advancing, guaranteeing zero state loss across container restarts (`4121` ms restart recovery verified in `docs/_measured/hitl_restart_recovery.json`).
- **Tool Plane (`gateway/`)**: Mediates 100% of external API calls. Downstream credentials and tool schemas are partitioned strictly in `registries[tenant_id]`. No workflow or LLM output can address another tenant's tools.

## 3. Durable State Machine Transitions

1. `INGEST`: Persists initial workflow record and input payload (`step_index = 1`).
2. `PLAN`: Calls `ModelGatewayClient` (offline deterministic router or live Loom proxy) to extract structured fields and screen untrusted text fields for prompt injections (`step_index = 2`).
3. `EXECUTE_READ_TOOLS`: Executes declarative `read_plan` queries via MCP Gateway, capturing verified source records into `cited_evidence` (`step_index = 3`).
4. `EVALUATE_POLICY`: Computes `derived_fields` and evaluates priority-ordered `rules` using `core/policy_eval.py` (a whitelisted Python AST evaluator with zero `eval()` calls) (`step_index = 4`).
5. `HITL_GATE`:
   - `BLOCK` -> transitions workflow to `REJECTED` (`step_index = 5`).
   - `REQUIRE_HITL` -> creates a `PENDING` row in `approval_requests`, checkpoints state, and pauses workflow in `AWAITING_APPROVAL` (`step_index = 5`).
   - `AUTO_APPROVE` -> advances directly to `EXECUTE_WRITE_TOOLS`.
6. `EXECUTE_WRITE_TOOLS`: Invokes the declared mutating MCP tool with a deterministic `Idempotency-Key`, checkpoints the receipt, and transitions workflow to `COMPLETED` (`step_index = 6`).

## 4. OpenTelemetry `gen_ai.*` Telemetry Flow

Every node emits OpenTelemetry spans tagged with `gen_ai.system`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `chassis.tenant_id`, `chassis.workflow_id`, `chassis.node`, `chassis.harness_version`, `chassis.policy_decision`, and `chassis.cost_usd`. When `OTEL_EXPORTER_OTLP_ENDPOINT` is configured, spans stream via OTLP/HTTP to Crucible; in all modes, structured JSONL spans are persisted locally.
