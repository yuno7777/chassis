# Chassis Deployment Guide

## 1. Zero-Key Local Deployment (Docker Compose)

Chassis boots completely offline with zero external API keys:

```bash
cp .env.example .env
docker compose up -d --build
```

Verify all 6 services are healthy:
```bash
docker compose ps
curl http://localhost:8001/health
curl http://localhost:8000/health
```

### Handling Host Port Collisions
If default ports (`5432`, `8000`, `8001`, `8101`, `8102`, `3000`) are already bound on your host, override them in `.env` without modifying `docker-compose.yml`:
```env
CHASSIS_PG_PORT=5439
CHASSIS_CORE_PORT=8100
CHASSIS_GATEWAY_PORT=8105
CHASSIS_WEB_PORT=3005
NEXT_PUBLIC_CORE_API_URL=http://localhost:8100
NEXT_PUBLIC_GATEWAY_API_URL=http://localhost:8105
```

---

## 2. Switching to Live Loom & Crucible

To connect Chassis to a live **Loom** model gateway and **Crucible** OTLP collector, update `.env` and restart `core`:

```env
MODEL_GATEWAY_MODE=loom
LOOM_BASE_URL=http://loom-proxy:8080/v1
LOOM_API_KEY=<scoped-loom-api-key>
LOOM_DEFAULT_MODEL=chassis-router-compact
OTEL_EXPORTER_OTLP_ENDPOINT=http://crucible-collector:4318/v1/traces
```

```bash
docker compose up -d core
```

No code changes are required—`core/model_gateway.py` switches automatically to OpenAI-compatible Chat Completions with `X-Chassis-Tenant-Id`, `X-Chassis-Workflow-Id`, and `X-Chassis-Harness-Version` routing headers.

---

## 3. Onboarding a New Enterprise Tenant

1. Create `tenants/<new_tenant_id>/` containing 4 declarative YAML files:
   - `tenant.yaml` (rate limits, PII redaction policy, RBAC role scopes)
   - `openapi_tools.yaml` (REST-to-MCP tool manifest with `mutating` flags)
   - `policy.yaml` (extraction specs, `read_plan`, `derived_fields`, priority-ordered AST `rules`)
   - `prompts.yaml` (system prompt & untrusted content delimiters)
2. Restart `gateway` and `core` (no image rebuild required; `./tenants` is mounted read-only):
   ```bash
   docker compose restart gateway core
   ```

---

## 4. Terraform Cloud Security Provisioning

Per-tenant VPC subnets, security groups, KMS keys, Secrets Manager namespaces, and least-privilege IAM roles live in `infra/terraform/`.

Validate locally (uses native `terraform` or automatic `docker:hashicorp/terraform:1.9` fallback):
```bash
uv run python scripts/run_terraform.py fmt -check -recursive
uv run python scripts/run_terraform.py init -backend=false -input=false
uv run python scripts/run_terraform.py validate
```

To provision into AWS, configure a remote S3/DynamoDB backend, remove the offline mock credentials in `infra/terraform/providers.tf`, and run `terraform plan` / `terraform apply`.
