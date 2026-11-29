<div align="center">

# CHASSIS

### Repeatable Multi-Tenant Forward Deployed Engineering (FDE) Deployment Kit

*Build the engine, brakes, and safety cage **once**. Deploy completely different enterprise AI verticals in **minutes** purely via declarative YAML—with **zero changes** to core orchestrator or gateway code.*

<br />

<!-- Status & Proof Badges -->
<p>
  <a href="https://github.com/yuno7777/chassis/actions/workflows/ci.yml">
    <img src="https://img.shields.io/github/actions/workflow/status/yuno7777/chassis/ci.yml?style=for-the-badge&logo=githubactions&logoColor=white&label=CI" alt="CI Status" />
  </a>
  <img src="https://img.shields.io/badge/Core_Diff_(Tenant_B)-0_Files-10b981?style=for-the-badge&logo=git&logoColor=white" alt="Zero Core Diff" />
  <img src="https://img.shields.io/badge/Cross--Tenant_Leaks-0_/_8_Checks-10b981?style=for-the-badge&logo=shield&logoColor=white" alt="Zero Cross-Tenant Leaks" />
  <img src="https://img.shields.io/badge/HITL_Restart_Recovery-PASS-4f46e5?style=for-the-badge&logo=postgresql&logoColor=white" alt="HITL Durability Pass" />
  <img src="https://img.shields.io/badge/Local_Mode-Zero_API_Keys-0ea5e9?style=for-the-badge&logo=docker&logoColor=white" alt="Zero API Keys" />
</p>

<!-- Tech Stack Badges -->
<p>
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js_15-TypeScript-000000?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js 15" />
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16" />
  <img src="https://img.shields.io/badge/Terraform-1.9-844FBA?style=flat-square&logo=terraform&logoColor=white" alt="Terraform" />
  <img src="https://img.shields.io/badge/OpenTelemetry-gen__ai.*-F5A800?style=flat-square&logo=opentelemetry&logoColor=white" alt="OpenTelemetry" />
</p>

<!-- Navigation Button Tiles -->
<p>
  <a href="docs/CHASSIS_GUIDE.pdf">
    <img src="https://img.shields.io/badge/Read_Visual_PDF_Guide-6_Pages-4f46e5?style=for-the-badge&logo=adobeacrobatreader&logoColor=white" alt="Visual PDF Guide" />
  </a>
  <a href="#live-operations--sign-off-ui-1080p">
    <img src="https://img.shields.io/badge/Screenshots-1080p_UI-ec4899?style=for-the-badge&logo=nextdotjs&logoColor=white" alt="1080p Screenshots" />
  </a>
  <a href="#zero-key-quick-start">
    <img src="https://img.shields.io/badge/Quick_Start-3_Steps-10b981?style=for-the-badge&logo=rocket&logoColor=white" alt="Quick Start" />
  </a>
  <a href="#how-it-works">
    <img src="https://img.shields.io/badge/Architecture-Diagram-0f172a?style=for-the-badge&logo=diagramsdotnet&logoColor=white" alt="Architecture" />
  </a>
  <a href="#measured-benchmarks">
    <img src="https://img.shields.io/badge/Benchmarks-900_Eval_Runs-f59e0b?style=for-the-badge&logo=chartdotjs&logoColor=white" alt="Benchmarks" />
  </a>
  <a href="docs/FDE_FIELD_NOTES.md">
    <img src="https://img.shields.io/badge/FDE_Field_Notes-Post--Mortem-6366f1?style=for-the-badge&logo=markdown&logoColor=white" alt="FDE Field Notes" />
  </a>
</p>

</div>

---

## What Is Chassis? (In Plain English)

Most enterprise AI projects die in "pilot purgatory" because every new customer forces engineers to fork the backend, rewrite auth, hardcode ERP/Okta API glue, and pray a container restart doesn't wipe out pending human approvals.

**Chassis fixes this with the "Universal Car Frame" pattern:**
- You engineer the **engine, brakes, and safety cage once**:
  - A **Multi-Tenant MCP Gateway** (`gateway/`) that acts like *hotel keycards* (OAuth 2.1 RS256 JWTs, per-tenant tool isolation, rate limits, bidirectional PII redaction, idempotency keys, and tamper-proof SHA-256 audit logs).
  - A **Durable Orchestrator Engine** (`core/`) that acts like *video-game save checkpoints* (Postgres-backed 6-node state machine that pauses for human sign-off and resumes cleanly even after a live container restart).
  - **Terraform Isolation Boundaries** (`infra/terraform/`) that provision *separate locked vaults and private hallways* per customer (isolated subnets, security groups, KMS keys, Secrets Manager prefixes, and least-privilege IAM).
- Then, to onboard a completely new enterprise vertical, an FDE drops **4 declarative YAML files** under `tenants/<tenant_id>/`—**zero lines of `core/` or `gateway/` touched**.

> **Want a non-jargon visual walkthrough with diagrams & an interview cheat sheet?** Open **[`docs/CHASSIS_GUIDE.pdf`](docs/CHASSIS_GUIDE.pdf)**.

---

## Proof at a Glance (100% Real Local Measurements)

Every number below is read verbatim from live execution artifacts in [`docs/_measured/`](docs/_measured/) (`Windows 11 AMD64`, `Intel i7-13620H`, `16` logical cores, `15.8 GB RAM`).

<table>
  <tr>
    <td align="center" width="25%">
      <h3>1.03 min</h3>
      <b>Tenant B Onboarding</b><br />
      <sub><code>250</code> YAML lines &middot; <code>0</code> files changed in <code>core/</code> &amp; <code>gateway/</code></sub>
    </td>
    <td align="center" width="25%">
      <h3>0 Leaks</h3>
      <b>8 / 8 Isolation Checks</b><br />
      <sub>OAuth scoping, spoof block, PII redaction, DB-trigger immutability</sub>
    </td>
    <td align="center" width="25%">
      <h3>PASS</h3>
      <b>Live Container Restart</b><br />
      <sub><code>4121 ms</code> restart &middot; <code>126 ms</code> resume &middot; exact-once ERP write</sub>
    </td>
    <td align="center" width="25%">
      <h3>92.67% / 90.0%</h3>
      <b>v3 Guardrails Accuracy</b><br />
      <sub>Up from <code>58.0% / 50.0%</code> across <code>900</code> eval runs</sub>
    </td>
  </tr>
</table>

---

## Two Unrelated Businesses, One Exact Engine

Chassis runs two completely different enterprise verticals side-by-side on the exact same containers without branching a single line of core Python:

| | Tenant A: **Apex Freight & Logistics** (`freight_logistics`) | Tenant B: **Nimbus SaaS IT** (`saas_it_onboarding`) |
| :--- | :--- | :--- |
| **Workflow** | Carrier invoice & customs tariff exception triage | Okta / Jira / Slack employee access provisioning |
| **Read-Only Lookups** | ERP Purchase Order, Vendor Sanctions, Customs HS Code | Okta User Profile, RBAC Catalog, Jira Manager Approval |
| **Auto-Approve** | Verified PO with variance `<= $5,000` (`FRT-006`) | Active employee + standard role + manager approval (`IT-005`) |
| **Human Sign-Off (HITL)** | Discrepancy `> $5,000` (`FRT-003`) or HS mismatch (`FRT-004`) | Privileged roles (`okta_super_admin`, `aws_prod_admin`, `IT-004`) |
| **Auto-Block** | Sanctioned vendor (`FRT-001`) or prompt injection (`FRT-002`) | Terminated user (`IT-001`), SoD conflict (`IT-003`), injection (`IT-002`) |
| **Core / Gateway Diff** | Baseline tagged `tenant-a-complete` | **`0` files changed** (`250` YAML lines in `1.03 min`) |

---

## How It Works

```mermaid
flowchart LR
    EV["Incoming Event\n(Invoice / Jira Webhook)"] --> CORE["Core Durable Engine\ncore/ :8000\n6-Node State Machine"]
    CORE <--> PG[("Postgres 16\nCheckpoints · Approvals\nIdempotency · Audit Log")]
    CORE -->|"RS256 Scoped JWT"| GW["Multi-Tenant MCP Gateway\ngateway/ :8001\nOAuth · Rate Limit · PII · Hash Chain"]
    GW -->|"freight:*"| TA["Freight ERP Sandbox\n:8101"]
    GW -->|"it:*"| TB["SaaS IT Sandbox\n:8102"]
    UI["Next.js 15 Ops UI\nweb/ :3000\nTenant Switcher & HITL Queue"] <-->|"Approve / Resume"| CORE
    UI <-->|"Audit & JWT"| GW
    CORE -.->|"MODEL_GATEWAY_MODE=loom"| LOOM["Loom\nModel Gateway"]
    CORE -.->|"OTel gen_ai.* Spans"| CRUC["Crucible -> Sifter\nEval & Post-Training"]
```

---

## Core Capabilities

| Pillar | What It Does | Key Files |
| :--- | :--- | :--- |
| **OAuth 2.1 MCP Gateway** | RS256 JWT + JWKS, tenant-partitioned OpenAPI-to-MCP registry, spoof protection (`403`), sliding-window rate limits (`429`), bidirectional Luhn/regex PII redaction, `Idempotency-Key` enforcement (`400`/`409`), and Postgres-trigger immutable SHA-256 audit ledger | [`gateway/app.py`](gateway/app.py), [`gateway/auth.py`](gateway/auth.py), [`gateway/audit.py`](gateway/audit.py) |
| **Crash-Proof HITL Engine** | 6-node Postgres-checkpointed state machine (`INGEST -> PLAN -> EXECUTE_READ_TOOLS -> EVALUATE_POLICY -> HITL_GATE -> EXECUTE_WRITE_TOOLS`) with whitelisted AST policy rules (zero `eval()`) | [`core/engine.py`](core/engine.py), [`core/policy_eval.py`](core/policy_eval.py), [`core/schema.sql`](core/schema.sql) |
| **Declarative Tenant Swap** | 4 YAML manifests per tenant (`tenant.yaml`, `openapi_tools.yaml`, `policy.yaml`, `prompts.yaml`) mounted read-only and loaded dynamically at startup | [`tenants/freight_logistics/`](tenants/freight_logistics/), [`tenants/saas_it_onboarding/`](tenants/saas_it_onboarding/) |
| **Operations & Sign-Off UI** | Dark-mode Next.js 15 + TypeScript + Tailwind console with scoped tenant switcher, role selector, live demo scenario dispatcher, HITL approval queue, checkpoint drawer, and audit chain verifier | [`web/src/app/page.tsx`](web/src/app/page.tsx) |
| **Terraform Isolation IaC** | Per-tenant private VPC subnets, egress-only security groups, rotating KMS keys, isolated Secrets Manager prefixes, and IAM roles with explicit `Deny` on other tenants' secrets | [`infra/terraform/main.tf`](infra/terraform/main.tf), [`infra/terraform/iam.tf`](infra/terraform/iam.tf) |
| **4-Pillar Suite Wiring** | Zero-key `offline` mode by default; flip `.env` to route models through **Loom**, stream `gen_ai.*` OTel spans to **Crucible**, and feed hard trajectories into **Sifter** | [`core/model_gateway.py`](core/model_gateway.py), [`core/telemetry.py`](core/telemetry.py) |

---

## Live Operations & Sign-Off UI (1080p)

### 1. Tenant A — Apex Freight `$7,450` Discrepancy HITL Queue (`FRT-003`)
*OAuth-scoped session (`freight_logistics | approver`), live demo dispatcher, cited ERP PO/vendor/customs evidence, and proposed idempotent `freight:file_dispute` action.*

![Apex Freight HITL Approval Queue](docs/assets/dashboard_freight_hitl.png)

### 2. Durable Postgres Checkpoint Timeline Drawer
*Every state machine transition (`INGEST -> PLAN -> EXECUTE_READ_TOOLS -> EVALUATE_POLICY -> HITL_GATE`) persisted to Postgres with full derived metrics and cited evidence.*

![Postgres Checkpoint Timeline Drawer](docs/assets/dashboard_checkpoint_drawer.png)

### 3. Tenant B — Nimbus SaaS IT Privileged Grant HITL (`IT-004`) + Live PII Redaction
*Switching tenants mints a fresh RS256 JWT (`saas_it_onboarding | approver`), clears prior tenant state, and shows live `[REDACTED_EMAIL]` PII filtering in `it:get_user`.*

![Nimbus SaaS IT HITL Queue](docs/assets/dashboard_saas_it.png)

### 4. Immutable Hash-Chained Tenant Audit Ledger
*Append-only Postgres audit log displaying `ALLOW` / `REPLAY` decisions, deterministic `Idempotency-Key` values, `EMAIL ×1` PII redaction badges, latency, and SHA-256 hashes.*

![Immutable Hash-Chained Audit Log](docs/assets/dashboard_audit_log.png)

---

## Measured Benchmarks

### 300-Task (900-Execution) Domain Eval Progression

Evaluated across `150` edge-case tasks per tenant (6 categories: clean, noisy OCR/malformed, high-value/privileged HITL, missing/policy violations, prompt injections, duplicate retries + PII) over 3 progressive harness iterations:

| Tenant (150 Edge-Case Tasks Each) | `v1_naive` | `v2_validated_cited` | `v3_strict_guardrails` | Lift (`v1 -> v3`) | `v3` p50 | `v3` p95 | Avg Cost / Run |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Apex Freight & Logistics** (`freight_logistics`) | `58.0%` (`87/150`) | `59.33%` (`89/150`) | **`92.67%` (`139/150`)** | `+34.67 pp` | `4.14 ms` | `6.7 ms` | `$0.000057` |
| **Nimbus SaaS IT** (`saas_it_onboarding`) | `50.0%` (`75/150`) | `56.67%` (`85/150`) | **`90.0%` (`135/150`)** | `+40.00 pp` | `2.98 ms` | `4.48 ms` | `$0.000058` |

### Security, Durability & Repeatability Verification

| Verification Suite | Measured Outcome | Raw Artifact |
| :--- | :--- | :--- |
| **Cross-Tenant Security Isolation** | **8 / 8 passed**, **0 cross-tenant leaks** | [`gateway_isolation_results.json`](docs/_measured/gateway_isolation_results.json) |
| **HITL Container-Restart Durability** | **PASS (`COMPLETED`)** across `docker compose restart core gateway` (`4121` ms restart, `126` ms resume, `1` downstream dispute call) | [`hitl_restart_recovery.json`](docs/_measured/hitl_restart_recovery.json) |
| **Tenant B Zero-Code Repeatability** | **`1.03` min (`61.56` s)**, **`250` YAML lines**, **`0` files changed** in `core/` & `gateway/` | [`tenant_b_onboarding.json`](docs/_measured/tenant_b_onboarding.json) |
| **Crucible Trace Export** | **`300` OTel/JSONL traces** exported (including `26` real residual hard cases for Sifter) | [`crucible_traces.jsonl`](evals/exports/crucible_traces.jsonl) |

---

## Enterprise AI Suite Integration

| Pillar | Role | Integration Point in Chassis |
| :--- | :--- | :--- |
| **Loom** | Cost- and latency-engineered OpenAI-compatible model gateway | `MODEL_GATEWAY_MODE=loom`, `LOOM_BASE_URL=http://loom-proxy:8080/v1` |
| **Crucible** | OpenTelemetry-native agent trace-eval & ablation harness | `OTEL_EXPORTER_OTLP_ENDPOINT` + [`evals/exports/crucible_traces.jsonl`](evals/exports/crucible_traces.jsonl) |
| **Sifter** | RLVR & rejection-sampling post-training flywheel | Consumes failed/hard trajectories exported from Crucible (`11` freight OCR + `15` IT malformed) |
| **Chassis** | Repeatable multi-tenant FDE deployment kit (**this repo**) | Declarative `tenants/*.yaml`, OAuth 2.1 MCP Gateway, durable Postgres HITL engine |

---

## Zero-Key Quick Start

Boot the entire 6-container stack locally with **zero external API keys** (`MODEL_GATEWAY_MODE=offline`):

```bash
git clone https://github.com/yuno7777/chassis.git && cd chassis
cp .env.example .env
docker compose up -d --build
```

### Local Service Map
*(Override ports in `.env` via `CHASSIS_*_PORT` if a host port is already in use.)*

| Service | Default URL | Purpose |
| :--- | :--- | :--- |
| **Operations & HITL Sign-Off UI** | `http://localhost:3000` | Tenant switcher, live demo triggers, HITL approvals, checkpoints, audit log |
| **Core Durable Orchestrator** | `http://localhost:8000/health` | Workflow execution, Postgres checkpoints, HITL resume API |
| **Multi-Tenant MCP Gateway** | `http://localhost:8001/health` | OAuth 2.1 JWT/JWKS, scoped MCP tools, PII redaction, audit verify |
| **Freight ERP Sandbox (Tenant A)** | `http://localhost:8101/health` | Simulated POs, customs HS codes, vendor sanctions, disputes |
| **SaaS IT Sandbox (Tenant B)** | `http://localhost:8102/health` | Simulated Okta directory, SoD conflicts, RBAC roles, Jira/Slack |

### Run Tests, Evals & Terraform Checks Locally

```bash
uv sync --locked
uv run pytest -v
uv run python evals/runner.py --all-iterations --output docs/_measured/eval_results.json --crucible-export evals/exports/crucible_traces.jsonl
uv run python scripts/run_terraform.py validate
```

---

## Documentation & Architecture Decision Records

| Document | Description |
| :--- | :--- |
| **[`docs/CHASSIS_GUIDE.pdf`](docs/CHASSIS_GUIDE.pdf)** | **6-page plain-English visual guide**, SVG diagrams, measured charts & 1-page interview cheat sheet |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Control/data plane boundaries, 6-node state machine, MCP lifecycle, OTel spans |
| [`docs/API_SPECIFICATION.md`](docs/API_SPECIFICATION.md) | Full REST & MCP endpoint reference, JWT claims, `Idempotency-Key` semantics, error codes |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model, OAuth 2.1 scoping, PII redaction, hash-chained audit logs, prompt-injection defense |
| [`docs/EXPERIMENTS_AND_BENCHMARKS.md`](docs/EXPERIMENTS_AND_BENCHMARKS.md) | Hardware profile, 900-run category breakdowns, HITL container-restart recovery timings |
| [`docs/FDE_FIELD_NOTES.md`](docs/FDE_FIELD_NOTES.md) | Honest FDE post-mortem on what generalized vs. what stayed tenant-specific |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Zero-key Docker Compose setup, live Loom/Crucible cutover, Terraform cloud provisioning |
| [`docs/TESTING_STRATEGY.md`](docs/TESTING_STRATEGY.md) | 4-tier testing pyramid (isolation, restart durability, E2E workflows, 300-task evals) |
| [`docs/decisions/`](docs/decisions/) | 5 Architecture Decision Records ([ADR 001](docs/decisions/001-multi-tenant-mcp-gateway-oauth21.md) – [ADR 005](docs/decisions/005-terraform-least-privilege-isolation.md)) |
