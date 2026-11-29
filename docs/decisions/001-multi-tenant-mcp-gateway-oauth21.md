# ADR 001: Multi-Tenant MCP Gateway with OAuth 2.1 RS256 Scoping

## Status
Accepted

## Context
Giving LLM agents direct HTTP access to enterprise ERP, Okta, or Jira APIs creates severe blast-radius risks: credential sprawl, cross-tenant leakage, missing rate limits, raw PII leakage into logs, and duplicate side effects on retries.

## Decision
All external tool calls route through a centralized **Multi-Tenant MCP Gateway (`gateway/`)** that:
- Mints and verifies **RS256 OAuth 2.1 JWTs** (`iss`, `aud`, `sub`, `tenant_id`, `role`, `allowed_tools`, `jti`) and publishes `/.well-known/jwks.json`.
- Partitions OpenAPI-compiled MCP tools strictly in `registries[tenant_id]`, returning generic `403 Tool not authorized for tenant` on cross-tenant lookups.
- Enforces per-tenant sliding-window rate limits, bidirectional PII redaction, mandatory `Idempotency-Key` headers on mutating tools, and Postgres-trigger-enforced immutable hash-chained audit logs.

## Consequences
- **Positive**: Verified `8/8` security isolation checks with `0` cross-tenant leaks (`docs/_measured/gateway_isolation_results.json`).
- **Tradeoff**: Adds a lightweight HTTP hop (~2–4 ms locally) between `core` and downstream enterprise APIs.
