<div align="center">

<br />

# Chassis

<sub>**[ multi-tenant · crash-proof · declarative ]**</sub>

<br />

#### A repeatable Forward Deployed Engineering (FDE) deployment kit for enterprise AI workflows.

<sub>Build the gateway, state machine, and security boundaries once — onboard new enterprise verticals purely via YAML.</sub>

<br />

![Python](https://img.shields.io/badge/python-3.11+-000000?style=flat-square&logo=python&logoColor=white&labelColor=000)
![FastAPI](https://img.shields.io/badge/fastapi-0.115+-000000?style=flat-square&logo=fastapi&logoColor=white&labelColor=000)
![Next.js](https://img.shields.io/badge/next.js-15-000000?style=flat-square&logo=next.js&logoColor=white&labelColor=000)
![PostgreSQL](https://img.shields.io/badge/postgres-16-000000?style=flat-square&logo=postgresql&logoColor=white&labelColor=000)
![Terraform](https://img.shields.io/badge/terraform-1.9-000000?style=flat-square&logo=terraform&logoColor=white&labelColor=000)
![OpenTelemetry](https://img.shields.io/badge/otel-gen__ai.*-000000?style=flat-square&logo=opentelemetry&logoColor=white&labelColor=000)

<br />

![core diff](https://img.shields.io/badge/tenant_b_core_diff-0_files-A78BFA?style=flat-square&labelColor=000)
![isolation](https://img.shields.io/badge/cross--tenant_leaks-0%2F8_checks-A78BFA?style=flat-square&labelColor=000)
![durability](https://img.shields.io/badge/hitl_restart_recovery-pass-A78BFA?style=flat-square&labelColor=000)
![runtime](https://img.shields.io/badge/local_mode-zero_api_keys-A78BFA?style=flat-square&labelColor=000)

<br />

`╌────────────────────────────────────────────────────────╌`

</div>

<br />

```
   On every incoming enterprise event (invoice, customs alert, Jira/Slack request):

   ▸  authenticates →   validates RS256 OAuth 2.1 JWT & blocks spoofed X-Tenant-Id headers
   ▸  isolates      →   resolves tools strictly inside registries[jwt.tenant_id] (never cross-tenant)
   ▸  redacts       →   strips SSNs, Luhn credit cards, API secrets & emails in both directions
   ▸  verifies      →   runs read-only ERP / Okta / Jira lookups & cites matched source records
   ▸  evaluates     →   runs declarative YAML policy rules via a whitelisted AST engine (zero eval())
   ▸  checkpoints   →   persists every node to Postgres — pauses cleanly on human sign-off (HITL)
   ▸  recovers      →   survives live container restarts without losing approval context
   ▸  executes      →   calls mutating APIs exact-once via deterministic Idempotency-Key headers
   ▸  audits        →   appends to a Postgres-trigger immutable SHA-256 hash-chained ledger
   ▸  traces        →   emits OpenTelemetry gen_ai.* spans for Crucible & Sifter post-training
```

<br />

> No forked customer codebases. No external API keys required to boot locally.
> Drop 4 YAML files under `tenants/<tenant_id>/`, restart the containers, and ship a new vertical.
> Want the plain-English visual walkthrough? Open **[`docs/CHASSIS_GUIDE.pdf`](docs/CHASSIS_GUIDE.pdf)**.

<br />

---

<br />

## What makes it different

<table>
<tr>
<td width="33%" valign="top">

#### ◆ zero-code tenant onboarding

Onboarded a completely unrelated second vertical (**Nimbus SaaS IT**: Okta/Jira/Slack) after **Apex Freight & Logistics** in **1.03 min** (`250` lines of YAML) with **0 files changed** in `core/` or `gateway/` vs. tag `tenant-a-complete`.

</td>
<td width="33%" valign="top">

#### ◆ OAuth 2.1 MCP gateway

Every tool call goes through a tenant-partitioned MCP gateway with RS256 JWT + JWKS verification, sliding-window rate limits (`429`), bidirectional PII redaction, mandatory `Idempotency-Key` writes (`400`/`409`), and `8/8` isolation checks passed (`0` leaks).

</td>
<td width="33%" valign="top">

#### ◆ crash-proof HITL state machine

Every node transition writes to Postgres `workflow_checkpoints` and `approval_requests`. Verified across a live `docker compose restart core gateway` (`4121 ms` restart, `126 ms` resume, `1` exact-once downstream ERP dispute call).

</td>
</tr>
<tr>
<td valign="top">

#### ◆ safe declarative policies

Business rules live in `policy.yaml` and run through a whitelisted Python AST evaluator (`core/policy_eval.py`) — zero `eval()`, deterministic math & Segregation-of-Duties checks, and `100%` prompt-injection blocking under `v3_strict_guardrails`.

</td>
<td valign="top">

#### ◆ immutable hash-chained audit

Postgres `BEFORE UPDATE OR DELETE` triggers block tampering at the database engine level, while per-tenant SHA-256 hash chaining lets auditors verify ledger integrity in one call (`GET /audit/verify`).

</td>
<td valign="top">

#### ◆ Terraform & 4-pillar suite wiring

`infra/terraform/` provisions per-tenant private subnets, restrictive security groups, rotating KMS keys, and explicit IAM `Deny` on other tenants' secrets. Flip `.env` to route live traffic through **Loom** and stream `gen_ai.*` traces to **Crucible** → **Sifter**.

</td>
</tr>
</table>

<br />

---

<br />

## Architecture

```mermaid
flowchart LR
    EV["Incoming Event<br/>Invoice · Jira · Slack"] --> CORE["Core Durable Engine<br/>:8000 · 6-Node State Machine"]
    CORE <--> PG[("Postgres 16<br/>Checkpoints · Approvals<br/>Idempotency · Audit Log")]
    CORE -->|"RS256 JWT"| GW["Multi-Tenant MCP Gateway<br/>:8001 · OAuth · PII · Rate Limit"]
    GW -->|"freight:*"| TA["Freight ERP Sandbox<br/>:8101"]
    GW -->|"it:*"| TB["SaaS IT Sandbox<br/>:8102"]
    UI["Next.js 15 Ops UI<br/>:3000"] <--> CORE
    UI <--> GW
    CORE -.->|"LOOM_BASE_URL"| LOOM["Loom Gateway"]
    CORE -.->|"OTel gen_ai.*"| CRUC["Crucible → Sifter"]
```

<br />

---

<br />

## Operations & HITL Dashboard

<sub>Dark-mode Next.js 15 console with live tenant switching, role-gated `Approve & Resume`, Postgres checkpoint timelines, and audit hash verification.</sub>

<br />

![Apex Freight HITL Approval Queue](docs/assets/dashboard_freight_hitl.png)

<details>
<summary><b>More 1080p screenshots — Checkpoint Drawer · Tenant B (SaaS IT + PII Redaction) · Immutable Audit Log</b></summary>

<br />

**Postgres Checkpoint Timeline Drawer**
![Postgres Checkpoint Timeline Drawer](docs/assets/dashboard_checkpoint_drawer.png)

<br />

**Tenant B (`saas_it_onboarding`) — `okta_super_admin` HITL + Live `[REDACTED_EMAIL]` PII Filter**
![Nimbus SaaS IT HITL Queue](docs/assets/dashboard_saas_it.png)

<br />

**Immutable Hash-Chained Audit Ledger (`ALLOW` · `REPLAY` · `Idempotency-Key` · `EMAIL ×1`)**
![Immutable Hash-Chained Audit Log](docs/assets/dashboard_audit_log.png)

</details>

<br />

---

<br />

## Measured Benchmarks

<sub>All numbers measured locally on `Windows 11 (AMD64)`, `Intel i7-13620H` (`16` cores, `15.8 GB RAM`) and stored verbatim in [`docs/_measured/`](docs/_measured/).</sub>

<br />

### 300-task domain evals across 3 harness iterations (`900` total runs)

| tenant (150 edge-case tasks each) | `v1_naive` | `v2_validated_cited` | `v3_strict_guardrails` | v3 p50 | v3 p95 | avg cost / run |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Apex Freight & Logistics** (`freight_logistics`) | `58.0%` (`87/150`) | `59.33%` (`89/150`) | **`92.67%` (`139/150`)** | `4.14 ms` | `6.7 ms` | `$0.000057` |
| **Nimbus SaaS IT** (`saas_it_onboarding`) | `50.0%` (`75/150`) | `56.67%` (`85/150`) | **`90.0%` (`135/150`)** | `2.98 ms` | `4.48 ms` | `$0.000058` |

<br />

### Security, durability & repeatability

| verification | measured result | artifact |
| :--- | :--- | :--- |
| **cross-tenant isolation** | **8 / 8 passed**, **0 leaks** | [`gateway_isolation_results.json`](docs/_measured/gateway_isolation_results.json) |
| **HITL container restart** | **PASS (`COMPLETED`)** — `4121 ms` restart, `126 ms` resume, `1` ERP write | [`hitl_restart_recovery.json`](docs/_measured/hitl_restart_recovery.json) |
| **Tenant B repeatability** | **`1.03 min` (`61.56 s`)**, **`250` YAML lines**, **`0` core/gateway files changed** | [`tenant_b_onboarding.json`](docs/_measured/tenant_b_onboarding.json) |
| **Crucible OTel export** | **`300` JSONL traces** (`26` real residual hard cases ready for **Sifter**) | [`crucible_traces.jsonl`](evals/exports/crucible_traces.jsonl) |

<br />

---

<br />

## Quick start

<sub>Zero external API keys required (`MODEL_GATEWAY_MODE=offline`). Boots all 6 containers locally.</sub>

```bash
git clone https://github.com/yuno7777/chassis.git && cd chassis
cp .env.example .env
docker compose up -d --build
```

Open **`http://localhost:3000`** — switch between **Apex Freight & Logistics** and **Nimbus SaaS IT**, dispatch a live demo scenario, and test HITL sign-off.

<br />

<details>
<summary><b>Services, local test commands & live Loom / Crucible cutover — click to expand</b></summary>

<br />

### Default ports *(override via `CHASSIS_*_PORT` in `.env`)*

| service | url |
| :--- | :--- |
| Operations & HITL Sign-Off UI | `http://localhost:3000` |
| Core Durable Orchestrator | `http://localhost:8000/health` |
| Multi-Tenant MCP Gateway | `http://localhost:8001/health` |
| Freight ERP Sandbox (Tenant A) | `http://localhost:8101/health` |
| SaaS IT Sandbox (Tenant B) | `http://localhost:8102/health` |

### Run tests, 900-run evals & Terraform validation

```bash
uv sync --locked
uv run pytest -v
uv run python evals/runner.py --all-iterations --output docs/_measured/eval_results.json --crucible-export evals/exports/crucible_traces.jsonl
uv run python scripts/run_terraform.py validate
```

### Connect to live Loom & Crucible

```env
MODEL_GATEWAY_MODE=loom
LOOM_BASE_URL=http://loom-proxy:8080/v1
LOOM_API_KEY=<your-loom-key>
OTEL_EXPORTER_OTLP_ENDPOINT=http://crucible-collector:4318/v1/traces
```

</details>

<br />

---

<br />

## Documentation

| doc | what's inside |
| :--- | :--- |
| **[`docs/CHASSIS_GUIDE.pdf`](docs/CHASSIS_GUIDE.pdf)** | 6-page plain-English visual guide, diagrams, charts & 1-page interview cheat sheet |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | control/data plane boundaries, 6-node state machine, OTel telemetry |
| [`docs/API_SPECIFICATION.md`](docs/API_SPECIFICATION.md) | REST & MCP endpoints, RS256 JWT claims, `Idempotency-Key` semantics |
| [`docs/SECURITY.md`](docs/SECURITY.md) | threat model, OAuth 2.1 scoping, PII redaction, hash-chained audit ledger |
| [`docs/EXPERIMENTS_AND_BENCHMARKS.md`](docs/EXPERIMENTS_AND_BENCHMARKS.md) | hardware profile, 900-run category breakdowns, HITL restart timings |
| [`docs/FDE_FIELD_NOTES.md`](docs/FDE_FIELD_NOTES.md) | honest post-mortem on what generalized vs. what stayed tenant-specific |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | offline Docker stack, Loom/Crucible cutover, Terraform provisioning |
| [`docs/TESTING_STRATEGY.md`](docs/TESTING_STRATEGY.md) | isolation, restart durability, E2E workflows & 300-task eval pyramid |
| [`docs/decisions/`](docs/decisions/) | 5 Architecture Decision Records ([001](docs/decisions/001-multi-tenant-mcp-gateway-oauth21.md) – [005](docs/decisions/005-terraform-least-privilege-isolation.md)) |
