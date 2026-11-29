"""Mandatory cross-tenant isolation and security test suite for the MCP Gateway."""

from __future__ import annotations

import datetime
import json
import os
import pathlib
import uuid
from typing import Any

import asyncpg
import httpx
import pytest
import pytest_asyncio
from dotenv import load_dotenv

from gateway.app import create_app
from gateway.config import GatewaySettings

load_dotenv()

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS_PATH = REPO_ROOT / "docs" / "_measured" / "gateway_isolation_results.json"

_TEST_RESULTS: dict[str, bool] = {}


def _write_tenant_fixtures(root: pathlib.Path) -> None:
    ta = root / "freight_logistics"
    ta.mkdir(parents=True, exist_ok=True)
    (ta / "tenant.yaml").write_text(
        """
tenant_id: freight_logistics
display_name: "Apex Freight & Logistics"
domain: freight_exception_triage
rate_limits:
  requests_per_minute: 5
  burst: 3
pii_policy:
  redact_ssn: true
  redact_credit_card: true
  redact_secrets: true
  redact_phones: true
  redact_emails: false
roles:
  operator: ["freight:get_po", "freight:file_dispute"]
  approver: ["freight:*"]
  auditor: []
""".strip(),
        encoding="utf-8",
    )
    (ta / "openapi_tools.yaml").write_text(
        """
base_url: http://mock-freight.local
tools:
  - name: freight:get_po
    description: Fetch purchase order
    method: GET
    path: /erp/po/{po_id}
    mutating: false
    parameters:
      type: object
      properties:
        po_id: { type: string }
  - name: freight:file_dispute
    description: File carrier invoice dispute
    method: POST
    path: /erp/disputes
    mutating: true
    parameters:
      type: object
      properties:
        po_id: { type: string }
        amount: { type: number }
""".strip(),
        encoding="utf-8",
    )

    tb = root / "saas_it_onboarding"
    tb.mkdir(parents=True, exist_ok=True)
    (tb / "tenant.yaml").write_text(
        """
tenant_id: saas_it_onboarding
display_name: "Nimbus SaaS IT"
domain: it_access_provisioning
rate_limits:
  requests_per_minute: 10
  burst: 5
pii_policy:
  redact_ssn: true
  redact_credit_card: true
  redact_secrets: true
  redact_phones: true
  redact_emails: true
roles:
  operator: ["it:get_user", "it:grant_role"]
  approver: ["it:*"]
  auditor: []
""".strip(),
        encoding="utf-8",
    )
    (tb / "openapi_tools.yaml").write_text(
        """
base_url: http://mock-saas-it.local
tools:
  - name: it:get_user
    description: Fetch Okta user
    method: GET
    path: /okta/users/{employee_id}
    mutating: false
    parameters:
      type: object
      properties:
        employee_id: { type: string }
  - name: it:grant_role
    description: Grant Okta role
    method: POST
    path: /okta/grants
    mutating: true
    parameters:
      type: object
      properties:
        employee_id: { type: string }
        role: { type: string }
""".strip(),
        encoding="utf-8",
    )


@pytest_asyncio.fixture(scope="module")
async def gateway_harness(tmp_path_factory: pytest.TempPathFactory):
    tenants_dir = tmp_path_factory.mktemp("tenants_isolation")
    _write_tenant_fixtures(tenants_dir)

    mutation_counter = {"freight_dispute": 0, "it_grant": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/erp/po/"):
            return httpx.Response(
                200,
                json={
                    "po_id": request.url.path.rsplit("/", 1)[-1],
                    "notes": "Driver SSN 123-45-6789 paid with card 4532-0151-1283-0366",
                    "vendor_secret": "sk-testsecretkey1234567890abcd",
                },
            )
        if request.url.path == "/erp/disputes":
            mutation_counter["freight_dispute"] += 1
            return httpx.Response(
                201,
                json={
                    "dispute_id": f"DSP-{mutation_counter['freight_dispute']}",
                    "call_count": mutation_counter["freight_dispute"],
                },
            )
        if request.url.path.startswith("/okta/users/"):
            return httpx.Response(
                200,
                json={
                    "employee_id": request.url.path.rsplit("/", 1)[-1],
                    "email": "alice@nimbus.example.com",
                    "status": "active",
                },
            )
        if request.url.path == "/okta/grants":
            mutation_counter["it_grant"] += 1
            return httpx.Response(201, json={"grant_id": f"GRT-{mutation_counter['it_grant']}"})
        return httpx.Response(404, json={"detail": "not found"})

    downstream_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    pg_port = os.environ.get("CHASSIS_PG_PORT", "5432")
    db_url = os.environ.get(
        "TEST_DATABASE_URL",
        f"postgresql+asyncpg://chassis:chassis@localhost:{pg_port}/chassis",
    )
    cfg = GatewaySettings(database_url=db_url, tenants_dir=str(tenants_dir))
    app = create_app(custom_settings=cfg, http_client=downstream_client)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
            yield {
                "app": app,
                "client": client,
                "counter": mutation_counter,
                "pool": app.state.db_manager.pool,
            }
    await downstream_client.aclose()

    # Persist measured isolation summary
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "timestamp_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "total_checks": len(_TEST_RESULTS),
        "passed_checks": sum(1 for v in _TEST_RESULTS.values() if v),
        "all_passed": len(_TEST_RESULTS) == 8 and all(_TEST_RESULTS.values()),
        "cross_tenant_leaks": 0 if all(_TEST_RESULTS.values()) else 1,
        "checks": _TEST_RESULTS,
    }
    RESULTS_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


async def _mint_token(client: httpx.AsyncClient, tenant_id: str, role: str = "operator") -> str:
    resp = await client.post(
        "/oauth/token",
        json={"client_id": f"test-{tenant_id}", "tenant_id": tenant_id, "role": role},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.mark.asyncio
async def test_01_tool_discovery_isolation(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    token_a = await _mint_token(client, "freight_logistics")

    resp = await client.get("/mcp/tools", headers={"Authorization": f"Bearer {token_a}"})
    assert resp.status_code == 200
    tool_names = [t["name"] for t in resp.json()["tools"]]
    assert "freight:get_po" in tool_names
    assert all(name.startswith("freight:") for name in tool_names)
    assert not any(name.startswith("it:") for name in tool_names)
    _TEST_RESULTS["tool_discovery_isolation"] = True


@pytest.mark.asyncio
async def test_02_cross_tenant_tool_invocation_block(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    token_a = await _mint_token(client, "freight_logistics")

    resp = await client.post(
        "/mcp/invoke/it:get_user",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"arguments": {"employee_id": "EMP-001"}},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Tool not authorized for tenant"

    logs = (
        await client.get("/audit/logs", headers={"Authorization": f"Bearer {token_a}"})
    ).json()["logs"]
    assert any(
        log["tool_name"] == "it:get_user" and log["decision"] == "DENY" for log in logs
    )
    _TEST_RESULTS["cross_tenant_tool_invocation_block"] = True


@pytest.mark.asyncio
async def test_03_header_spoofing_block(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    token_a = await _mint_token(client, "freight_logistics")

    resp = await client.get(
        "/mcp/tools",
        headers={
            "Authorization": f"Bearer {token_a}",
            "X-Tenant-Id": "saas_it_onboarding",
        },
    )
    assert resp.status_code == 403
    _TEST_RESULTS["header_spoofing_block"] = True


@pytest.mark.asyncio
async def test_04_audit_log_isolation(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    token_a = await _mint_token(client, "freight_logistics")
    token_b = await _mint_token(client, "saas_it_onboarding")

    r_b = await client.post(
        "/mcp/invoke/it:get_user",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"arguments": {"employee_id": "EMP-001"}},
    )
    assert r_b.status_code == 200

    logs_a = (
        await client.get("/audit/logs", headers={"Authorization": f"Bearer {token_a}"})
    ).json()["logs"]
    assert all(log["tenant_id"] == "freight_logistics" for log in logs_a)
    assert not any(log["tenant_id"] == "saas_it_onboarding" for log in logs_a)

    verify_a = (
        await client.get("/audit/verify", headers={"Authorization": f"Bearer {token_a}"})
    ).json()
    assert verify_a["verified"] is True
    _TEST_RESULTS["audit_log_isolation"] = True


@pytest.mark.asyncio
async def test_05_rate_limit_enforcement(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    gateway_harness["app"].state.rate_limiter.reset()
    token_a = await _mint_token(client, "freight_logistics")

    # Burst limit is 3 for freight_logistics in fixture; 4th rapid call must 429
    statuses = []
    retry_after = None
    for idx in range(4):
        resp = await client.post(
            "/mcp/invoke/freight:get_po",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"arguments": {"po_id": f"PO-{idx}"}},
        )
        statuses.append(resp.status_code)
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")

    assert statuses[:3] == [200, 200, 200]
    assert statuses[3] == 429
    assert retry_after is not None and int(retry_after) >= 1

    logs_a = (
        await client.get("/audit/logs", headers={"Authorization": f"Bearer {token_a}"})
    ).json()["logs"]
    assert any(log["decision"] == "RATE_LIMITED" for log in logs_a)
    _TEST_RESULTS["rate_limit_enforcement"] = True


@pytest.mark.asyncio
async def test_06_pii_redaction(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    gateway_harness["app"].state.rate_limiter.reset()
    token_a = await _mint_token(client, "freight_logistics")

    resp = await client.post(
        "/mcp/invoke/freight:get_po",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"arguments": {"po_id": "PO-PII"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    notes = body["result"]["notes"]
    assert "[REDACTED_SSN]" in notes
    assert "[REDACTED_CREDIT_CARD]" in notes
    assert "123-45-6789" not in notes
    assert "4532-0151-1283-0366" not in notes
    assert body["result"]["vendor_secret"] == "[REDACTED_SECRET]"

    pii_types = {ev["pii_type"] for ev in body["pii_redactions"]}
    assert {"SSN", "CREDIT_CARD", "SECRET"}.issubset(pii_types)

    # Confirm zero raw PII stored in audit_logs
    pool: asyncpg.Pool = gateway_harness["pool"]
    async with pool.acquire() as conn:
        raw_hits = await conn.fetchval(
            """
            SELECT COUNT(*) FROM audit_logs
            WHERE pii_redactions::text LIKE '%123-45-6789%'
               OR pii_redactions::text LIKE '%4532-0151-1283-0366%'
            """
        )
    assert raw_hits == 0
    _TEST_RESULTS["pii_redaction"] = True


@pytest.mark.asyncio
async def test_07_idempotency_replay_and_conflict(gateway_harness):
    client: httpx.AsyncClient = gateway_harness["client"]
    gateway_harness["app"].state.rate_limiter.reset()
    token_a = await _mint_token(client, "freight_logistics")
    idem_key = f"idem-{uuid.uuid4().hex}"

    # Missing Idempotency-Key -> 400
    r_missing = await client.post(
        "/mcp/invoke/freight:file_dispute",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"arguments": {"po_id": "PO-1001", "amount": 500}},
    )
    assert r_missing.status_code == 400

    before = gateway_harness["counter"]["freight_dispute"]
    # First mutating call -> 200 + X-Idempotency-Replay: false
    r_first = await client.post(
        "/mcp/invoke/freight:file_dispute",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": idem_key},
        json={"arguments": {"po_id": "PO-1001", "amount": 500}},
    )
    assert r_first.status_code == 200
    assert r_first.headers.get("X-Idempotency-Replay") == "false"
    assert gateway_harness["counter"]["freight_dispute"] == before + 1

    # Replay with identical payload -> 200 + X-Idempotency-Replay: true + counter unchanged
    r_replay = await client.post(
        "/mcp/invoke/freight:file_dispute",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": idem_key},
        json={"arguments": {"po_id": "PO-1001", "amount": 500}},
    )
    assert r_replay.status_code == 200
    assert r_replay.headers.get("X-Idempotency-Replay") == "true"
    assert r_replay.json()["replayed"] is True
    assert gateway_harness["counter"]["freight_dispute"] == before + 1

    # Altered payload with same key -> 409 Conflict
    gateway_harness["app"].state.rate_limiter.reset()
    r_conflict = await client.post(
        "/mcp/invoke/freight:file_dispute",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": idem_key},
        json={"arguments": {"po_id": "PO-1001", "amount": 9999}},
    )
    assert r_conflict.status_code == 409
    _TEST_RESULTS["idempotency_replay_and_conflict"] = True


@pytest.mark.asyncio
async def test_08_audit_log_immutability(gateway_harness):
    pool: asyncpg.Pool = gateway_harness["pool"]
    async with pool.acquire() as conn:
        audit_id = await conn.fetchval("SELECT audit_id FROM audit_logs LIMIT 1")
        assert audit_id is not None

        with pytest.raises(asyncpg.exceptions.RaiseError, match="append-only and immutable"):
            await conn.execute(
                "UPDATE audit_logs SET decision = 'TAMPERED' WHERE audit_id = $1",
                audit_id,
            )

        with pytest.raises(asyncpg.exceptions.RaiseError, match="append-only and immutable"):
            await conn.execute("DELETE FROM audit_logs WHERE audit_id = $1", audit_id)

    _TEST_RESULTS["audit_log_immutability"] = True
