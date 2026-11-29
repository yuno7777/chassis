# FDE Field Notes: Repeatability Post-Mortem

## 1. Objective & Measurement Protocol

The core Forward Deployed Engineering thesis behind Chassis is that **customer onboarding should be a configuration exercise, not a software engineering fork**. To prove this honestly, we:
1. Built `core/`, `gateway/`, `sandboxes/`, and Tenant A (`freight_logistics`), passed all E2E tests, and tagged the clean Git commit `tenant-a-complete`.
2. Started a wall-clock timer (`scripts/timer.py start tenant_b`), onboarded a completely unrelated vertical—Tenant B (`saas_it_onboarding`: Okta/Jira/Slack RBAC provisioning)—passed all Tenant B E2E tests, and stopped the timer (`scripts/timer.py stop tenant_b`).
3. Audited `git diff --name-only tenant-a-complete HEAD -- core/ gateway/`.

### Measured Repeatability Proof (`docs/_measured/tenant_b_onboarding.json`)

| Metric | Measured Result |
| :--- | :--- |
| **Tenant B ID** | `saas_it_onboarding` (Nimbus SaaS IT) |
| **Baseline Git Tag** | `tenant-a-complete` |
| **Wall-Clock Onboarding Time** | **`1.03` minutes (`61.56` seconds)** |
| **Total Declarative YAML Lines** | **`250` lines** across 4 files |
| `tenants/saas_it_onboarding/tenant.yaml` | `23` lines |
| `tenants/saas_it_onboarding/openapi_tools.yaml` | `92` lines |
| `tenants/saas_it_onboarding/policy.yaml` | `123` lines |
| `tenants/saas_it_onboarding/prompts.yaml` | `12` lines |
| **Files Changed in `core/`** | **`0`** |
| **Files Changed in `gateway/`** | **`0`** |

---

## 2. What Generalized Cleanly (Zero Customer Forking)

- **Multi-Tenant MCP Gateway (`gateway/`)**: OAuth 2.1 RS256 JWT issuance, JWKS publishing, tenant-partitioned OpenAPI-to-MCP registry, per-tenant rate limiting, bidirectional PII redaction, `Idempotency-Key` enforcement, and SHA-256 hash-chained immutable audit logging required **zero edits** for Tenant B.
- **Durable Postgres-Checkpointed Orchestrator (`core/`)**: The 6-node state machine (`INGEST -> PLAN -> EXECUTE_READ_TOOLS -> EVALUATE_POLICY -> HITL_GATE -> EXECUTE_WRITE_TOOLS`), safe AST expression evaluator (`core/policy_eval.py`), and `POST /workflows/{id}/decision` HITL resume loop handled both freight invoice triage and Okta RBAC provisioning identically.
- **Operations & HITL Sign-Off UI (`web/`)**: Switching between Tenant A and Tenant B immediately mints a new scoped JWT and renders each tenant's pending approvals, cited source evidence, workflow checkpoints, and audit logs with zero tenant-specific UI components.
- **Terraform Isolation Modules (`infra/terraform/`)**: Adding a tenant is a single entry in `var.tenants`, automatically provisioning a private subnet, restrictive security group, dedicated KMS key, Secrets Manager namespace, and least-privilege IAM role.

---

## 3. What Remained Tenant-Specific (By Design)

- **Domain Policy Thresholds & Rules (`policy.yaml`)**: Freight uses `$5,000` discrepancy tolerances, customs HS code matching, and sanctions checks; SaaS IT uses terminated-employee blocks, Segregation-of-Duties (SoD) conflict matrices, contractor prod-DB restrictions, and privileged-role HITL gates.
- **Downstream API Adapters (`openapi_tools.yaml`)**: Each enterprise has its own REST endpoints, path parameters, and read vs. mutating tool boundaries.
- **Domain Rubrics & Evaluation Datasets (`prompts.yaml`, `evals/datasets/`)**: Realistic edge-case testing requires vertical-specific failure modes (e.g., OCR digit corruption on scanned carrier bills vs. shorthand role aliases in Slack/Jira tickets).

---

## 4. Real Edge-Case Lesson Learned During Onboarding

During Tenant A E2E validation (prior to tagging `tenant-a-complete`), our OCR ID normalizer initially replaced `O -> 0` and `I -> 1` across the entire string after the first hyphen—which accidentally mutated `VND-SANCTIONED-01` into `VND-SANCT10NED-01`! Restricting OCR digit repair to only the trailing numeric segment (`rsplit("-", 1)` when digits are present) fixed the issue permanently for all tenants. Similarly, our 300-task eval suite surfaced `26` genuine residual parsing edge cases (`11` post-decimal `.O0` OCR numbers in Freight and `15` multi-token alias phrasings in SaaS IT), now exported to `evals/exports/crucible_traces.jsonl` for Sifter post-training.
