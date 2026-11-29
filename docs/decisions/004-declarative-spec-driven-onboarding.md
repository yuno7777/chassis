# ADR 004: Declarative Spec-Driven Tenant Onboarding

## Status
Accepted

## Context
Traditional FDE deployments fork orchestrator code for each customer, creating unmaintainable snowflaked branches and multi-week onboarding cycles.

## Decision
Drive 100% of tenant-specific behavior from 4 declarative YAML manifests under `tenants/<tenant_id>/` (`tenant.yaml`, `openapi_tools.yaml`, `policy.yaml`, `prompts.yaml`), evaluated by a whitelisted Python AST policy engine (`core/policy_eval.py`) with zero `eval()` calls.

## Consequences
- **Positive**: Tenant B (`saas_it_onboarding`) was onboarded in `1.03` minutes (`61.56` s) using `250` lines of YAML with **`0` files modified** in `core/` or `gateway/` (`docs/_measured/tenant_b_onboarding.json`).
- **Tradeoff**: Complex non-declarative transformations must either be expressed as safe AST expressions or exposed as clean upstream API fields.
