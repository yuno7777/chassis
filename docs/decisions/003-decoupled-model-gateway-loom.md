# ADR 003: Decoupled Model Gateway (Loom + Zero-Key Offline Mode)

## Status
Accepted

## Context
Coupling orchestrator code directly to a single vendor LLM SDK blocks cost routing, prevents local zero-key reproducibility for CI/reviewers, and mixes model selection with workflow state management.

## Decision
Abstract all model calls behind `core/model_gateway.py` controlled by `MODEL_GATEWAY_MODE`:
- `loom`: Sends standard OpenAI-compatible Chat Completions requests to `LOOM_BASE_URL` with `X-Chassis-Tenant-Id`, `X-Chassis-Workflow-Id`, and `X-Chassis-Harness-Version` headers.
- `offline` (default): Executes a deterministic zero-key reasoning engine that supports all 3 harness iterations (`v1_naive`, `v2_validated_cited`, `v3_strict_guardrails`) and emits realistic token/cost receipts and OTel `gen_ai.*` spans.

## Consequences
- **Positive**: Entire Docker Compose stack, test suite, and 900-execution eval suite run reproducibly with zero API keys, while switching to live Loom requires only `.env` changes.
- **Tradeoff**: Offline mode uses deterministic extraction heuristics rather than live generative text synthesis.
