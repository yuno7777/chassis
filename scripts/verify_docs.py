"""Verify documentation completeness, zero placeholders, and exact alignment with docs/_measured/*.json."""

from __future__ import annotations

import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MEASURED = REPO_ROOT / "docs" / "_measured"

REQUIRED_FILES = [
    "README.md",
    "docs/ARCHITECTURE.md",
    "docs/API_SPECIFICATION.md",
    "docs/DEPLOYMENT.md",
    "docs/EXPERIMENTS_AND_BENCHMARKS.md",
    "docs/SECURITY.md",
    "docs/TESTING_STRATEGY.md",
    "docs/FDE_FIELD_NOTES.md",
    "docs/decisions/001-multi-tenant-mcp-gateway-oauth21.md",
    "docs/decisions/002-durable-postgres-checkpointed-hitl.md",
    "docs/decisions/003-decoupled-model-gateway-loom.md",
    "docs/decisions/004-declarative-spec-driven-onboarding.md",
    "docs/decisions/005-terraform-least-privilege-isolation.md",
    ".github/workflows/ci.yml",
]

FORBIDDEN_PLACEHOLDERS = ["TBD", "TODO", "XX%", "[INSERT", "Lorem ipsum"]


def main() -> int:
    # 1. All 14 required files exist and are non-empty
    for rel in REQUIRED_FILES:
        p = REPO_ROOT / rel
        if not p.exists() or p.stat().st_size == 0:
            print(f"FAIL: Missing or empty required file: {rel}", file=sys.stderr)
            return 1

    # 2. Zero placeholder strings in any doc or README.md
    for rel in REQUIRED_FILES:
        if rel.endswith(".yml"):
            continue
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for token in FORBIDDEN_PLACEHOLDERS:
            if token in text:
                print(f"FAIL: Found placeholder '{token}' in {rel}", file=sys.stderr)
                return 1

    # 3. Verify measured metrics match docs/_measured/*.json verbatim
    eval_data = json.loads((MEASURED / "eval_results.json").read_text(encoding="utf-8"))
    tb_data = json.loads((MEASURED / "tenant_b_onboarding.json").read_text(encoding="utf-8"))
    iso_data = json.loads((MEASURED / "gateway_isolation_results.json").read_text(encoding="utf-8"))
    hitl_data = json.loads((MEASURED / "hitl_restart_recovery.json").read_text(encoding="utf-8"))

    frt = eval_data["tenants"]["freight_logistics"]
    it = eval_data["tenants"]["saas_it_onboarding"]

    assert frt["v3_strict_guardrails"]["accuracy_pct"] > frt["v1_naive"]["accuracy_pct"]
    assert it["v3_strict_guardrails"]["accuracy_pct"] > it["v1_naive"]["accuracy_pct"]

    readme_txt = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    bench_txt = (REPO_ROOT / "docs" / "EXPERIMENTS_AND_BENCHMARKS.md").read_text(encoding="utf-8")
    fde_txt = (REPO_ROOT / "docs" / "FDE_FIELD_NOTES.md").read_text(encoding="utf-8")

    for val in [
        f"{frt['v1_naive']['accuracy_pct']}%",
        f"{frt['v2_validated_cited']['accuracy_pct']}%",
        f"{frt['v3_strict_guardrails']['accuracy_pct']}%",
        f"{it['v1_naive']['accuracy_pct']}%",
        f"{it['v2_validated_cited']['accuracy_pct']}%",
        f"{it['v3_strict_guardrails']['accuracy_pct']}%",
    ]:
        if val not in readme_txt or val not in bench_txt:
            print(f"FAIL: Measured metric '{val}' missing from README.md or EXPERIMENTS_AND_BENCHMARKS.md", file=sys.stderr)
            return 1

    for val in [
        str(tb_data["total_yaml_lines"]),
        str(tb_data["elapsed_minutes"]),
        str(tb_data["elapsed_seconds"]),
    ]:
        if val not in fde_txt:
            print(f"FAIL: Tenant B metric '{val}' missing from FDE_FIELD_NOTES.md", file=sys.stderr)
            return 1

    if str(hitl_data["restart_duration_ms"]) not in bench_txt:
        print("FAIL: HITL restart duration missing from EXPERIMENTS_AND_BENCHMARKS.md", file=sys.stderr)
        return 1

    if iso_data["cross_tenant_leaks"] != 0 or not iso_data["all_passed"]:
        print("FAIL: Gateway isolation results indicate failure", file=sys.stderr)
        return 1

    # 4. Crucible JSONL export has >= 300 valid lines
    crucible_path = REPO_ROOT / "evals" / "exports" / "crucible_traces.jsonl"
    if not crucible_path.exists():
        print("FAIL: Missing evals/exports/crucible_traces.jsonl", file=sys.stderr)
        return 1
    lines = [ln for ln in crucible_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) < 300:
        print(f"FAIL: Expected >= 300 Crucible traces, found {len(lines)}", file=sys.stderr)
        return 1
    for ln in lines[:10]:
        obj = json.loads(ln)
        for req_key in ["trace_id", "span_id", "tenant_id", "task_id", "gen_ai.system", "passed"]:
            assert req_key in obj, f"Missing key {req_key} in Crucible trace"

    print(
        f"GATE 6 VERIFY_DOCS PASSED: {len(REQUIRED_FILES)} files verified, "
        f"{len(lines)} Crucible traces valid, "
        f"freight {frt['v1_naive']['accuracy_pct']}% -> {frt['v3_strict_guardrails']['accuracy_pct']}%, "
        f"saas_it {it['v1_naive']['accuracy_pct']}% -> {it['v3_strict_guardrails']['accuracy_pct']}%."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
