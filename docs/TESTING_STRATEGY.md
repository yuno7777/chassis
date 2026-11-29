# Testing Strategy

Chassis validates every architectural claim through a 4-tier verification pyramid executed against live Postgres and containerized services.

## 1. Cross-Tenant Isolation & Gateway Security (`tests/test_gateway_isolation.py`)
Runs 8 automated tests against a live Postgres 16 database and writes `docs/_measured/gateway_isolation_results.json`:
1. Tool discovery isolation (`GET /mcp/tools`)
2. Cross-tenant invocation block (`403` + `DENY` audit record)
3. `X-Tenant-Id` header spoofing block (`403`)
4. Tenant-scoped audit log isolation + SHA-256 hash-chain verification
5. Sliding-window & burst rate limit enforcement (`429` + `Retry-After`)
6. Bidirectional PII redaction (SSN, Luhn credit card, API secrets) with zero raw PII persisted in Postgres
7. Mutating tool `Idempotency-Key` enforcement (`400` missing, `200` replay with counter == `1`, `409` conflict)
8. Database-engine `audit_logs` immutability (`UPDATE` and `DELETE` rejected by Postgres trigger)

## 2. HITL Container-Restart Durability (`tests/test_hitl_durability.py`)
Proves checkpoint persistence across real infrastructure restarts:
- Submits a `$7,450` Tenant A freight discrepancy -> verifies `AWAITING_APPROVAL` and Postgres checkpoint (`#131`).
- Executes live `docker compose restart core gateway` (`4121` ms).
- Verifies workflow remains `AWAITING_APPROVAL` with intact evidence, approves via `approver` JWT (`126` ms resume), and verifies `COMPLETED` with exactly `1` downstream ERP dispute call.

## 3. End-to-End Tenant Workflows (`tests/test_tenant_a_e2e.py`, `tests/test_tenant_b_e2e.py`)
Validates both unrelated enterprise verticals (`freight_logistics` and `saas_it_onboarding`) across auto-approve, HITL pause/approve (plus `403` RBAC check blocking `operator` approvals), and policy blocks (sanctions, terminated users, SoD conflicts, prompt injections, and duplicate webhook idempotency).

## 4. 300-Task Domain Evaluation Suite (`evals/runner.py`)
Runs 150 edge-case tasks per tenant across 3 harness iterations (`900` total executions), computing overall & per-category accuracy, p50/p95 latency, cost per run, and exporting `300` Crucible-compatible OTel/JSONL traces (`evals/exports/crucible_traces.jsonl`).
