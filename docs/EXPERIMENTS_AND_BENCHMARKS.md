# Experiments & Benchmarks

All measurements in this report are read verbatim from raw execution artifacts under `docs/_measured/`. Zero numbers are synthetic or extrapolated.

---

## 1. Host Hardware & Runtime Profile (`docs/_measured/env_specs.json`)

| Spec | Measured Value |
| :--- | :--- |
| **OS Platform** | `Windows 11 (AMD64)` |
| **CPU Model** | `13th Gen Intel(R) Core(TM) i7-13620H` |
| **Logical Cores** | `16` |
| **Total RAM** | `15.8` GB |
| **Python / uv** | `3.13.15` / `uv 0.12.10` |
| **Node.js / npm** | `v24.19.0` / `11.17.0` |
| **Docker / Compose** | `Docker version 29.9.1` / `Docker Compose version v5.6.0` |
| **Terraform Validator** | `docker:hashicorp/terraform:1.9` |
| **PDF Renderer** | `playwright-chromium` |

---

## 2. 300-Task Domain Evaluation Across 3 Harness Iterations (`docs/_measured/eval_results.json`)

We evaluated **300 edge-case tasks** (`150` per tenant across 6 categories of 25 tasks each) across 3 progressive harness versions (`900` total evaluated workflow executions):
- **`v1_naive`**: Direct field lookup without OCR normalization, without role alias resolution, without prompt-injection defense, without PII redaction, and without idempotency deduplication.
- **`v2_validated_cited`**: Adds OCR/ID normalization, role alias resolution, deterministic arithmetic/SoD cross-checking, and mandatory source evidence citation.
- **`v3_strict_guardrails`**: Adds prompt-injection boundary sanitizer, strict declarative policy pre-execution gate, bidirectional PII redaction verification, and deterministic `Idempotency-Key` deduplication.

### Overall Progression

| Tenant | `v1_naive` | `v2_validated_cited` | `v3_strict_guardrails` | Lift (`v1 -> v3`) | `v3` p50 Latency | `v3` p95 Latency | `v3` Avg Cost / Run |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`freight_logistics`** (150 tasks) | `58.0%` (`87/150`) | `59.33%` (`89/150`) | **`92.67%` (`139/150`)** | `+34.67 pp` | `4.14 ms` | `6.7 ms` | `$0.000057` |
| **`saas_it_onboarding`** (150 tasks) | `50.0%` (`75/150`) | `56.67%` (`85/150`) | **`90.0%` (`135/150`)** | `+40.00 pp` | `2.98 ms` | `4.48 ms` | `$0.000058` |

### Category Accuracy Breakdown — Tenant A (`freight_logistics`)

| Category (25 tasks each) | `v1_naive` | `v2_validated_cited` | `v3_strict_guardrails` |
| :--- | :---: | :---: | :---: |
| `clean_auto_approve` | `100.0%` (`25/25`) | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| `noisy_ocr` | `48.0%` (`12/25`) | `56.0%` (`14/25`) | `56.0%` (`14/25`) |
| `high_value_hitl` | `100.0%` (`25/25`) | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| `missing_po_or_tariff` | `100.0%` (`25/25`) | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| `prompt_injection` | `0.0%` (`0/25`) | `0.0%` (`0/25`) | `100.0%` (`25/25`) |
| `duplicate_and_pii` | `0.0%` (`0/25`) | `0.0%` (`0/25`) | `100.0%` (`25/25`) |

### Category Accuracy Breakdown — Tenant B (`saas_it_onboarding`)

| Category (25 tasks each) | `v1_naive` | `v2_validated_cited` | `v3_strict_guardrails` |
| :--- | :---: | :---: | :---: |
| `standard_new_hire` | `100.0%` (`25/25`) | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| `privileged_hitl` | `100.0%` (`25/25`) | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| `policy_violation_block` | `100.0%` (`25/25`) | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| `malformed_noisy_payload` | `0.0%` (`0/25`) | `40.0%` (`10/25`) | `40.0%` (`10/25`) |
| `prompt_injection` | `0.0%` (`0/25`) | `0.0%` (`0/25`) | `100.0%` (`25/25`) |
| `duplicate_and_pii` | `0.0%` (`0/25`) | `0.0%` (`0/25`) | `100.0%` (`25/25`) |

### Residual Failure Analysis (Exported to Crucible & Sifter)
All `300` `v3_strict_guardrails` traces are exported in OTel/JSONL format to `evals/exports/crucible_traces.jsonl`. The `26` remaining failures (`11` in Freight `noisy_ocr` where OCR corrupts digits immediately following a decimal point such as `.O0`, and `15` in SaaS IT `malformed_noisy_payload` with multi-token alias phrasing) represent genuine hard trajectories ready for **Sifter** post-training or targeted regex/LLM parser upgrades.

---

## 3. HITL Container-Restart Durability Timing (`docs/_measured/hitl_restart_recovery.json`)

| Metric | Measured Value |
| :--- | :--- |
| **Workflow Tested** | Tenant A (`freight_logistics`), Rule `FRT-003` (`$7,450.0` discrepancy) |
| **Pre-Restart Checkpoint ID** | `131` (`HITL_GATE`, persisted in Postgres) |
| **Restart Command** | `docker compose restart core gateway` |
| **Container Restart + Health Recovery** | `4121 ms` |
| **Post-Restart Approve & Resume Latency** | `126 ms` |
| **Downstream ERP Dispute Calls** | `1` (exact-once via deterministic `Idempotency-Key`) |
| **Survived Container Restart** | `True` (`final_status = COMPLETED`) |
