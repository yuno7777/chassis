# ADR 002: Durable Postgres-Checkpointed HITL State Machine

## Status
Accepted

## Context
Enterprise human sign-offs (e.g., finance reviewing a `$7,450` freight discrepancy or security reviewing an `okta_super_admin` grant) take minutes to hours. Keeping paused workflows in process memory loses state on container restarts, deployments, or OOM events.

## Decision
Implement the 6-node Orchestrator-Worker Engine (`core/engine.py`) with synchronous Postgres checkpointing (`workflow_checkpoints` + `approval_requests`) at every node transition. Resuming via `POST /workflows/{id}/decision` hydrates state strictly from Postgres and executes mutating tools with a deterministic `Idempotency-Key`.

## Consequences
- **Positive**: Verified `survived_container_restart: true` across a live `docker compose restart core gateway` (`4121` ms restart, `126` ms resume, `1` downstream mutation; `docs/_measured/hitl_restart_recovery.json`).
- **Tradeoff**: Requires Postgres availability on every step transition.
