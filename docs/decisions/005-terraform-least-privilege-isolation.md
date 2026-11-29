# ADR 005: Terraform Least-Privilege Per-Tenant Infrastructure Isolation

## Status
Accepted

## Context
Application-level tenant checks alone are insufficient for enterprise compliance; defense-in-depth requires cloud-level network, encryption, and IAM isolation between tenants.

## Decision
Define declarative Terraform modules (`infra/terraform/`) driven by `var.tenants` that provision per-tenant private subnets, restrictive egress-only security groups (blocking lateral cross-tenant traffic), dedicated rotating KMS keys, isolated Secrets Manager prefixes (`chassis/<env>/<tenant_id>/*`), and IAM roles with an explicit `Deny` on all other tenants' secrets.

## Consequences
- **Positive**: Validated cleanly with `terraform fmt -check` and `terraform validate` (`docker:hashicorp/terraform:1.9`).
- **Tradeoff**: Adding a new production tenant requires running `terraform apply` in addition to committing `tenants/<tenant_id>/*.yaml`.
