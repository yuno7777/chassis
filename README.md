# Chassis: Repeatable Multi-Tenant FDE Deployment Kit

**Chassis** is the deployment pillar of a four-part enterprise AI systems suite (**Loom** · **Crucible** · **Sifter** · **Chassis**). It lets a Forward Deployed Engineer (FDE) onboard a completely new enterprise vertical purely through declarative YAML manifests—with **zero modifications** to the core orchestrator (`core/`) or Multi-Tenant MCP Gateway (`gateway/`).

> **New to the project?** Read the plain-English visual walkthrough at [`docs/CHASSIS_GUIDE.pdf`](docs/CHASSIS_GUIDE.pdf).

---

## Enterprise AI Suite Integration

| Pillar | Role | Integration Point in Chassis |
| :--- | :--- | :--- |
| **Loom** | Cost- and latency-engineered OpenAI-compatible model gateway | `MODEL_GATEWAY_MODE=loom`, `LOOM_BASE_URL=http://loom-proxy:8080/v1` (`core/model_gateway.py`) |
| **Crucible** | OpenTelemetry-native agent trace-eval & ablation harness | `OTEL_EXPORTER_OTLP_ENDPOINT` + `evals/exports/crucible_traces.jsonl` (`300` exported `v3` traces) |
| **Sifter** | RLVR & rejection-sampling post-training flywheel | Consumes failed/hard trajectories exported from Crucible (`11` freight OCR + `15` IT malformed cases) |
| **Chassis (this repo)** | Repeatable multi-tenant FDE deployment kit | Declarative `tenants/<tenant_id>/*.yaml`, OAuth 2.1 MCP Gateway, Postgres-checkpointed HITL engine |

---

## Measured Verification & Benchmark Summary

All numbers below are measured directly on local hardware (`Windows 11 (AMD64)`, `13th Gen Intel(R) Core(TM) i7-13620H`, `16` logical cores, `15.8` GB RAM) and stored verbatim in `docs/_measured/`.

### Security, Durability & Repeatability Proofs

| Claim | Measured Result | Evidence File |
| :--- | :--- | :--- |
| **Cross-Tenant Security Isolation** | **8 / 8 checks passed**, **0 cross-tenant leaks** | `docs/_measured/gateway_isolation_results.json` |
| **HITL Container-Restart Durability** | **PASS (`COMPLETED`)** across live `docker compose restart core gateway` (`4121` ms restart, `126` ms resume, `1` downstream dispute call) | `docs/_measured/hitl_restart_recovery.json` |
| **Tenant B Zero-Code Repeatability** | **`1.03` min (`61.56` s)** onboarding, **`250` YAML lines**, **`0` files changed** in `core/` and `gateway/` vs. `tenant-a-complete` | `docs/_measured/tenant_b_onboarding.json` |
| **Terraform Security Boundaries** | `terraform fmt -check` & `terraform validate` passed (`docker:hashicorp/terraform:1.9`) | `infra/terraform/` |

### 300-Task (900 Evaluations) Domain Eval Progression

| Tenant (150 Edge-Case Tasks Each) | `v1_naive` | `v2_validated_cited` | `v3_strict_guardrails` | `v3` p50 Latency | `v3` p95 Latency | `v3` Avg Cost / Run |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Apex Freight & Logistics** (`freight_logistics`) | `58.0%` (`87/150`) | `59.33%` (`89/150`) | **`92.67%` (`139/150`)** | `4.14 ms` | `6.7 ms` | `$0.000057` |
| **Nimbus SaaS IT** (`saas_it_onboarding`) | `50.0%` (`75/150`) | `56.67%` (`85/150`) | **`90.0%` (`135/150`)** | `2.98 ms` | `4.48 ms` | `$0.000058` |

---

## Zero-Key Quick Start

The entire stack boots locally with **zero external API keys** (`MODEL_GATEWAY_MODE=offline`):

```bash
cp .env.example .env
docker compose up -d --build
```

Services (default ports; override in `.env` if needed):
- **Next.js Operations & HITL Sign-Off UI**: `http://localhost:3000`
- **Core Durable Orchestrator API**: `http://localhost:8000/health`
- **Multi-Tenant MCP Gateway**: `http://localhost:8001/health`
- **Freight ERP Sandbox (Tenant A)**: `http://localhost:8101/health`
- **SaaS IT Sandbox (Tenant B)**: `http://localhost:8102/health`

Run tests and evaluations locally:

```bash
uv sync --locked
uv run pytest -v
uv run python evals/runner.py --all-iterations --output docs/_measured/eval_results.json --crucible-export evals/exports/crucible_traces.jsonl
```

---

## Documentation Index

- [`docs/CHASSIS_GUIDE.pdf`](docs/CHASSIS_GUIDE.pdf) — Plain-English visual guide & interview walkthrough cheat sheet
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — Control/data plane boundaries, state machine, MCP lifecycle
- [`docs/API_SPECIFICATION.md`](docs/API_SPECIFICATION.md) — REST & MCP endpoints, JWT claims, idempotency semantics
- [`docs/SECURITY.md`](docs/SECURITY.md) — Threat model, OAuth 2.1 scoping, PII redaction, immutable hash-chained audit logs
- [`docs/EXPERIMENTS_AND_BENCHMARKS.md`](docs/EXPERIMENTS_AND_BENCHMARKS.md) — Full 900-execution eval breakdown & hardware profile
- [`docs/FDE_FIELD_NOTES.md`](docs/FDE_FIELD_NOTES.md) — FDE post-mortem on generalization vs. tenant-specific configuration
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Local offline stack, live Loom/Crucible cutover, Terraform provisioning
- [`docs/TESTING_STRATEGY.md`](docs/TESTING_STRATEGY.md) — Isolation, durability, E2E, and 300-task eval testing pyramid
- [`docs/decisions/`](docs/decisions/) — 5 Architecture Decision Records (ADRs 001–005)
