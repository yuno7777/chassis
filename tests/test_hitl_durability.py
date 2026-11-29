"""Mandatory HITL durability test proving recovery across a live container restart."""

from __future__ import annotations

import datetime
import json
import os
import pathlib
import subprocess
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RECEIPT_PATH = REPO_ROOT / "docs" / "_measured" / "hitl_restart_recovery.json"

CORE_URL = f"http://localhost:{os.environ.get('CHASSIS_CORE_PORT', '8000')}"
GATEWAY_URL = f"http://localhost:{os.environ.get('CHASSIS_GATEWAY_PORT', '8001')}"
FREIGHT_URL = f"http://localhost:{os.environ.get('CHASSIS_FREIGHT_PORT', '8101')}"


def _wait_healthy(url: str, timeout_s: float = 45.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_err = ""
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{url}/health", timeout=3.0)
            if r.status_code == 200:
                return
            last_err = f"status={r.status_code}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.5)
    raise TimeoutError(f"Service {url} did not become healthy in {timeout_s}s: {last_err}")


def _mint_token(tenant_id: str, role: str) -> str:
    resp = httpx.post(
        f"{GATEWAY_URL}/oauth/token",
        json={"client_id": f"hitl-test-{role}", "tenant_id": tenant_id, "role": role},
        timeout=10.0,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_hitl_survives_live_container_restart() -> None:
    _wait_healthy(GATEWAY_URL)
    _wait_healthy(CORE_URL)
    _wait_healthy(FREIGHT_URL)

    # Record baseline ERP dispute counter
    before_disputes = httpx.get(f"{FREIGHT_URL}/erp/stats", timeout=5.0).json()["stats"][
        "disputes_filed"
    ]

    # 1. Submit Tenant A invoice with $7,450 discrepancy ($19,450 vs $12,000 PO-1001)
    op_token = _mint_token("freight_logistics", "operator")
    run_resp = httpx.post(
        f"{CORE_URL}/workflows/run",
        headers={"Authorization": f"Bearer {op_token}"},
        json={
            "workflow_type": "freight_invoice_exception",
            "harness_version": "v3_strict_guardrails",
            "input_payload": {
                "po_id": "PO-1001",
                "invoice_amount": 19450.00,
                "hs_code": "8504.40",
                "vendor_id": "VND-001",
                "notes": "Detention & port congestion surcharge billed by carrier",
            },
        },
        timeout=15.0,
    )
    assert run_resp.status_code == 200, run_resp.text
    wf_before = run_resp.json()
    workflow_id = wf_before["workflow_id"]

    # 2. Assert AWAITING_APPROVAL and Postgres checkpoint persisted
    assert wf_before["status"] == "AWAITING_APPROVAL"
    assert wf_before["approval_request"] is not None
    assert wf_before["approval_request"]["policy_rule_id"] == "FRT-003"
    assert len(wf_before["checkpoints"]) >= 5
    pre_restart_checkpoint_id = wf_before["checkpoints"][-1]["checkpoint_id"]

    # 3. Execute REAL container restart of core and gateway
    restart_started = time.perf_counter()
    proc = subprocess.run(
        ["docker", "compose", "restart", "core", "gateway"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"docker compose restart failed: {proc.stderr}"
    _wait_healthy(GATEWAY_URL)
    _wait_healthy(CORE_URL)
    restart_duration_ms = int((time.perf_counter() - restart_started) * 1000)

    # 4. Verify state is STILL AWAITING_APPROVAL with intact evidence after restart
    approver_token = _mint_token("freight_logistics", "approver")
    wf_after_restart = httpx.get(
        f"{CORE_URL}/workflows/{workflow_id}",
        headers={"Authorization": f"Bearer {approver_token}"},
        timeout=10.0,
    )
    assert wf_after_restart.status_code == 200, wf_after_restart.text
    wf_mid = wf_after_restart.json()
    assert wf_mid["status"] == "AWAITING_APPROVAL"
    assert len(wf_mid["approval_request"]["cited_evidence"]) >= 2
    assert wf_mid["approval_request"]["proposed_action"]["tool_name"] == "freight:file_dispute"

    # 5. Approve & resume workflow after restart
    resume_started = time.perf_counter()
    dec_resp = httpx.post(
        f"{CORE_URL}/workflows/{workflow_id}/decision",
        headers={"Authorization": f"Bearer {approver_token}"},
        json={"decision": "APPROVE", "comment": "Verified with carrier"},
        timeout=15.0,
    )
    resume_latency_ms = max(1, int((time.perf_counter() - resume_started) * 1000))
    assert dec_resp.status_code == 200, dec_resp.text
    wf_final = dec_resp.json()

    # 6. Verify COMPLETED, downstream ERP dispute called exactly once, audit trace recorded
    assert wf_final["status"] == "COMPLETED"
    assert wf_final["result_payload"]["write_response"]["ok"] is True

    after_disputes = httpx.get(f"{FREIGHT_URL}/erp/stats", timeout=5.0).json()["stats"][
        "disputes_filed"
    ]
    assert after_disputes == before_disputes + 1

    audit_resp = httpx.get(
        f"{GATEWAY_URL}/audit/logs",
        headers={"Authorization": f"Bearer {approver_token}"},
        timeout=10.0,
    )
    assert audit_resp.status_code == 200
    wf_logs = [row for row in audit_resp.json()["logs"] if row["workflow_id"] == workflow_id]
    assert any(row["tool_name"] == "freight:file_dispute" and row["decision"] == "ALLOW" for row in wf_logs)

    # 7. Write verified receipt
    RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    receipt = {
        "timestamp_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "tenant_id": "freight_logistics",
        "workflow_id": workflow_id,
        "policy_rule_id": "FRT-003",
        "discrepancy_usd": 7450.0,
        "pre_restart_checkpoint_id": pre_restart_checkpoint_id,
        "restart_command": "docker compose restart core gateway",
        "restart_duration_ms": restart_duration_ms,
        "post_restart_resume_latency_ms": resume_latency_ms,
        "downstream_dispute_delta": after_disputes - before_disputes,
        "survived_container_restart": True,
        "final_status": wf_final["status"],
    }
    RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
