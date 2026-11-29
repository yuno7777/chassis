"""Durable Postgres-checkpointed Orchestrator-Worker Engine."""

from __future__ import annotations

import datetime
import json
import time
import uuid
from typing import Any

import asyncpg
import httpx

from core.model_gateway import ModelGatewayClient
from core.policy_eval import render_template, safe_eval_expr
from core.specs import PolicyRule, TenantSpecBundle, TenantSpecLoader
from core.telemetry import ChassisTelemetry


class DurableWorkflowEngine:
    """Executes multi-tenant workflows with Postgres checkpoints and HITL pause/resume."""

    def __init__(
        self,
        *,
        pool: asyncpg.Pool,
        spec_loader: TenantSpecLoader,
        model_gateway: ModelGatewayClient,
        telemetry: ChassisTelemetry,
        gateway_base_url: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        self.pool = pool
        self.spec_loader = spec_loader
        self.model_gateway = model_gateway
        self.telemetry = telemetry
        self.gateway_base_url = gateway_base_url.rstrip("/")
        self.http_client = http_client

    async def _save_checkpoint(
        self,
        *,
        workflow_id: uuid.UUID,
        tenant_id: str,
        step_index: int,
        node_name: str,
        state: dict[str, Any],
    ) -> int:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO workflow_checkpoints (workflow_id, tenant_id, step_index, node_name, state_json)
                VALUES ($1, $2, $3, $4, $5::jsonb)
                ON CONFLICT (workflow_id, step_index)
                DO UPDATE SET node_name = EXCLUDED.node_name, state_json = EXCLUDED.state_json
                RETURNING checkpoint_id
                """,
                workflow_id,
                tenant_id,
                step_index,
                node_name,
                json.dumps(state, default=str),
            )
            return int(row["checkpoint_id"])

    async def _update_workflow(
        self,
        *,
        workflow_id: uuid.UUID,
        status: str,
        result_payload: dict[str, Any] | None = None,
        total_cost_usd: float = 0.0,
        total_latency_ms: int = 0,
    ) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE workflows
                SET status = $2,
                    result_payload = $3::jsonb,
                    total_cost_usd = $4,
                    total_latency_ms = $5,
                    updated_at = NOW()
                WHERE workflow_id = $1
                """,
                workflow_id,
                status,
                json.dumps(result_payload, default=str) if result_payload is not None else None,
                total_cost_usd,
                total_latency_ms,
            )

    async def _invoke_gateway_tool(
        self,
        *,
        bearer_token: str,
        tool_name: str,
        arguments: dict[str, Any],
        workflow_id: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {bearer_token}"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        resp = await self.http_client.post(
            f"{self.gateway_base_url}/mcp/invoke/{tool_name}",
            headers=headers,
            json={"arguments": arguments, "workflow_id": workflow_id},
        )
        if resp.status_code >= 400:
            return {
                "ok": False,
                "status_code": resp.status_code,
                "error": resp.text,
                "result": {},
                "replayed": False,
            }
        data = resp.json()
        return {
            "ok": data.get("status_code", 200) < 400,
            "status_code": data.get("status_code", resp.status_code),
            "result": data.get("result", {}),
            "replayed": data.get("replayed", False),
            "pii_redactions": data.get("pii_redactions", []),
        }

    def _evaluate_policy(
        self,
        *,
        bundle: TenantSpecBundle,
        extracted: dict[str, Any],
        tool_results: dict[str, Any],
        prompt_injection_detected: bool,
        harness_version: str,
    ) -> tuple[str, str, str, dict[str, Any], dict[str, Any] | None]:
        """Return (action, rule_id, reason, derived_values, proposed_action)."""
        eval_ctx: dict[str, Any] = {
            **extracted,
            **tool_results,
            "extracted": extracted,
            "tools": tool_results,
            "prompt_injection_detected": prompt_injection_detected,
            "harness_version": harness_version,
        }

        derived: dict[str, Any] = {}
        for field_name, expr in bundle.policy.derived_fields.items():
            try:
                val = safe_eval_expr(expr, {**eval_ctx, **derived})
            except Exception:
                val = None
            derived[field_name] = val
            eval_ctx[field_name] = val

        # Evaluate declarative rules in priority order
        matched_rule: PolicyRule | None = None
        for rule in bundle.policy.rules:
            try:
                if bool(safe_eval_expr(rule.condition, eval_ctx)):
                    matched_rule = rule
                    break
            except Exception:
                continue

        if matched_rule is None:
            action = bundle.policy.default_action
            rule_id = "DEFAULT"
            reason = bundle.policy.default_reason
            prop_spec = bundle.policy.default_proposed_action
        else:
            action = matched_rule.action
            rule_id = matched_rule.id
            reason = matched_rule.description
            if matched_rule.reason_template:
                try:
                    reason = str(safe_eval_expr(matched_rule.reason_template, eval_ctx))
                except Exception:
                    reason = matched_rule.description
            prop_spec = matched_rule.proposed_action

        proposed_action: dict[str, Any] | None = None
        if prop_spec is not None:
            proposed_action = {
                "tool_name": prop_spec.tool_name,
                "arguments": render_template(prop_spec.arguments, eval_ctx),
            }

        return action, rule_id, reason, derived, proposed_action

    async def run_workflow(
        self,
        *,
        tenant_id: str,
        bearer_token: str,
        workflow_type: str,
        input_payload: dict[str, Any],
        harness_version: str = "v3_strict_guardrails",
        external_idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        bundle = self.spec_loader.get(tenant_id)
        if bundle is None:
            raise ValueError(f"Tenant '{tenant_id}' is not loaded in TENANTS_DIR")

        started = time.perf_counter()
        workflow_id = uuid.uuid4()

        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO workflows (workflow_id, tenant_id, workflow_type, status, input_payload, harness_version)
                VALUES ($1, $2, $3, 'RUNNING', $4::jsonb, $5)
                """,
                workflow_id,
                tenant_id,
                workflow_type,
                json.dumps(input_payload, default=str),
                harness_version,
            )

        state: dict[str, Any] = {
            "workflow_id": str(workflow_id),
            "tenant_id": tenant_id,
            "workflow_type": workflow_type,
            "harness_version": harness_version,
            "input_payload": input_payload,
            "external_idempotency_key": external_idempotency_key,
        }

        # Node 1: INGEST
        with self.telemetry.span(
            name="chassis.node.ingest",
            tenant_id=tenant_id,
            workflow_id=str(workflow_id),
            node="INGEST",
            harness_version=harness_version,
        ):
            await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=1,
                node_name="INGEST",
                state=state,
            )

        # Node 2: PLAN (Model Gateway)
        with self.telemetry.span(
            name="chassis.node.plan",
            tenant_id=tenant_id,
            workflow_id=str(workflow_id),
            node="PLAN",
            harness_version=harness_version,
        ) as span_attrs:
            plan = await self.model_gateway.extract_and_plan(
                bundle=bundle,
                payload=input_payload,
                workflow_id=str(workflow_id),
                harness_version=harness_version,
            )
            span_attrs["gen_ai.request.model"] = plan.model
            span_attrs["gen_ai.usage.input_tokens"] = plan.input_tokens
            span_attrs["gen_ai.usage.output_tokens"] = plan.output_tokens
            span_attrs["chassis.cost_usd"] = plan.cost_usd

            state["extracted"] = plan.extracted
            state["prompt_injection_detected"] = plan.prompt_injection_detected
            state["injection_matches"] = plan.injection_matches
            state["plan_rationale"] = plan.rationale
            state["total_cost_usd"] = plan.cost_usd
            await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=2,
                node_name="PLAN",
                state=state,
            )

        # Node 3: EXECUTE_READ_TOOLS
        tool_results: dict[str, Any] = {}
        cited_evidence: list[dict[str, Any]] = []
        with self.telemetry.span(
            name="chassis.node.execute_read_tools",
            tenant_id=tenant_id,
            workflow_id=str(workflow_id),
            node="EXECUTE_READ_TOOLS",
            harness_version=harness_version,
        ):
            for step in bundle.policy.read_plan:
                ctx_now = {**plan.extracted, **tool_results, "extracted": plan.extracted}
                if step.when:
                    try:
                        if not bool(safe_eval_expr(step.when, ctx_now)):
                            tool_results[step.result_key] = {}
                            continue
                    except Exception:
                        tool_results[step.result_key] = {}
                        continue

                args = render_template(step.arguments, ctx_now)
                resp = await self._invoke_gateway_tool(
                    bearer_token=bearer_token,
                    tool_name=step.tool_name,
                    arguments=args,
                    workflow_id=str(workflow_id),
                )
                result_obj = resp.get("result", {}) if resp.get("ok") else {}
                tool_results[step.result_key] = result_obj
                if harness_version != "v1_naive" or resp.get("ok"):
                    cited_evidence.append(
                        {
                            "source_tool": step.tool_name,
                            "result_key": step.result_key,
                            "arguments": args,
                            "found": bool(resp.get("ok")),
                            "matched_fields": result_obj,
                        }
                    )

            state["tool_results"] = tool_results
            state["cited_evidence"] = cited_evidence
            await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=3,
                node_name="EXECUTE_READ_TOOLS",
                state=state,
            )

        # Node 4: EVALUATE_POLICY
        with self.telemetry.span(
            name="chassis.node.evaluate_policy",
            tenant_id=tenant_id,
            workflow_id=str(workflow_id),
            node="EVALUATE_POLICY",
            harness_version=harness_version,
        ) as span_attrs:
            action, rule_id, reason, derived, proposed_action = self._evaluate_policy(
                bundle=bundle,
                extracted=plan.extracted,
                tool_results=tool_results,
                prompt_injection_detected=plan.prompt_injection_detected,
                harness_version=harness_version,
            )
            span_attrs["chassis.policy_decision"] = action
            state["policy_action"] = action
            state["policy_rule_id"] = rule_id
            state["policy_reason"] = reason
            state["derived"] = derived
            state["proposed_action"] = proposed_action
            await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=4,
                node_name="EVALUATE_POLICY",
                state=state,
            )

        # Node 5: HITL_GATE
        if action == "BLOCK":
            total_latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            result_payload = {
                "decision": "BLOCK",
                "policy_rule_id": rule_id,
                "reason": reason,
                "derived": derived,
                "cited_evidence": cited_evidence,
            }
            state["final_result"] = result_payload
            await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=5,
                node_name="HITL_GATE",
                state=state,
            )
            await self._update_workflow(
                workflow_id=workflow_id,
                status="REJECTED",
                result_payload=result_payload,
                total_cost_usd=plan.cost_usd,
                total_latency_ms=total_latency_ms,
            )
            return await self.get_workflow(tenant_id=tenant_id, workflow_id=str(workflow_id))

        if action == "REQUIRE_HITL":
            total_latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            approval_id = uuid.uuid4()
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO approval_requests (
                        approval_id, workflow_id, tenant_id, policy_rule_id,
                        reason, cited_evidence, proposed_action, status
                    )
                    VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, 'PENDING')
                    """,
                    approval_id,
                    workflow_id,
                    tenant_id,
                    rule_id,
                    reason,
                    json.dumps(cited_evidence, default=str),
                    json.dumps(proposed_action or {}, default=str),
                )

            state["approval_id"] = str(approval_id)
            checkpoint_id = await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=5,
                node_name="HITL_GATE",
                state=state,
            )
            result_payload = {
                "decision": "REQUIRE_HITL",
                "approval_id": str(approval_id),
                "checkpoint_id": checkpoint_id,
                "policy_rule_id": rule_id,
                "reason": reason,
                "derived": derived,
                "cited_evidence": cited_evidence,
                "proposed_action": proposed_action,
            }
            await self._update_workflow(
                workflow_id=workflow_id,
                status="AWAITING_APPROVAL",
                result_payload=result_payload,
                total_cost_usd=plan.cost_usd,
                total_latency_ms=total_latency_ms,
            )
            return await self.get_workflow(tenant_id=tenant_id, workflow_id=str(workflow_id))

        # Node 6: AUTO_APPROVE -> EXECUTE_WRITE_TOOLS
        return await self._execute_write_node(
            workflow_id=workflow_id,
            tenant_id=tenant_id,
            bearer_token=bearer_token,
            state=state,
            started=started,
            step_index=6,
            harness_version=harness_version,
        )

    async def _execute_write_node(
        self,
        *,
        workflow_id: uuid.UUID,
        tenant_id: str,
        bearer_token: str,
        state: dict[str, Any],
        started: float,
        step_index: int,
        harness_version: str,
        approver_sub: str | None = None,
        approver_comment: str | None = None,
    ) -> dict[str, Any]:
        proposed_action = state.get("proposed_action")
        write_response: dict[str, Any] | None = None

        with self.telemetry.span(
            name="chassis.node.execute_write_tools",
            tenant_id=tenant_id,
            workflow_id=str(workflow_id),
            node="EXECUTE_WRITE_TOOLS",
            harness_version=harness_version,
        ) as span_attrs:
            span_attrs["chassis.policy_decision"] = state.get("policy_action", "AUTO_APPROVE")
            if proposed_action and proposed_action.get("tool_name"):
                idem_key = (
                    state.get("external_idempotency_key")
                    or f"{tenant_id}:{workflow_id}:{step_index}"
                )
                write_response = await self._invoke_gateway_tool(
                    bearer_token=bearer_token,
                    tool_name=proposed_action["tool_name"],
                    arguments=proposed_action.get("arguments", {}),
                    workflow_id=str(workflow_id),
                    idempotency_key=idem_key,
                )

            total_latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            result_payload = {
                "decision": state.get("policy_action", "AUTO_APPROVE"),
                "policy_rule_id": state.get("policy_rule_id", ""),
                "reason": state.get("policy_reason", ""),
                "derived": state.get("derived", {}),
                "cited_evidence": state.get("cited_evidence", []),
                "proposed_action": proposed_action,
                "write_response": write_response,
                "approved_by": approver_sub,
                "approver_comment": approver_comment,
            }
            state["write_response"] = write_response
            state["final_result"] = result_payload
            await self._save_checkpoint(
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                step_index=step_index,
                node_name="EXECUTE_WRITE_TOOLS",
                state=state,
            )
            await self._update_workflow(
                workflow_id=workflow_id,
                status="COMPLETED",
                result_payload=result_payload,
                total_cost_usd=float(state.get("total_cost_usd", 0.0)),
                total_latency_ms=total_latency_ms,
            )

        return await self.get_workflow(tenant_id=tenant_id, workflow_id=str(workflow_id))

    async def resume_with_decision(
        self,
        *,
        tenant_id: str,
        workflow_id: str,
        decision: str,
        comment: str,
        approver_sub: str,
        bearer_token: str,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        wf_uuid = uuid.UUID(workflow_id)

        async with self.pool.acquire() as conn:
            wf_row = await conn.fetchrow(
                "SELECT workflow_id, tenant_id, status, harness_version FROM workflows WHERE workflow_id = $1",
                wf_uuid,
            )
            if wf_row is None or wf_row["tenant_id"] != tenant_id:
                raise PermissionError("Workflow not found for tenant")
            if wf_row["status"] != "AWAITING_APPROVAL":
                raise ValueError(f"Workflow is in status '{wf_row['status']}', not AWAITING_APPROVAL")

            cp_row = await conn.fetchrow(
                """
                SELECT checkpoint_id, step_index, node_name, state_json
                FROM workflow_checkpoints
                WHERE workflow_id = $1
                ORDER BY step_index DESC
                LIMIT 1
                """,
                wf_uuid,
            )
            if cp_row is None:
                raise RuntimeError("Missing workflow checkpoint in Postgres")

            state = cp_row["state_json"]
            if isinstance(state, str):
                state = json.loads(state)
            next_step = int(cp_row["step_index"]) + 1

            decision_upper = decision.upper()
            if decision_upper not in {"APPROVE", "REJECT"}:
                raise ValueError("Decision must be APPROVE or REJECT")

            await conn.execute(
                """
                UPDATE approval_requests
                SET status = $2,
                    decided_by = $3,
                    decision_comment = $4,
                    decided_at = NOW()
                WHERE workflow_id = $1 AND tenant_id = $5 AND status = 'PENDING'
                """,
                wf_uuid,
                "APPROVED" if decision_upper == "APPROVE" else "REJECTED",
                approver_sub,
                comment,
                tenant_id,
            )

        if decision_upper == "REJECT":
            total_latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            result_payload = {
                "decision": "HUMAN_REJECTED",
                "policy_rule_id": state.get("policy_rule_id", ""),
                "reason": state.get("policy_reason", ""),
                "rejected_by": approver_sub,
                "comment": comment,
                "cited_evidence": state.get("cited_evidence", []),
            }
            state["final_result"] = result_payload
            await self._save_checkpoint(
                workflow_id=wf_uuid,
                tenant_id=tenant_id,
                step_index=next_step,
                node_name="HUMAN_REJECTED",
                state=state,
            )
            await self._update_workflow(
                workflow_id=wf_uuid,
                status="REJECTED",
                result_payload=result_payload,
                total_cost_usd=float(state.get("total_cost_usd", 0.0)),
                total_latency_ms=total_latency_ms,
            )
            return await self.get_workflow(tenant_id=tenant_id, workflow_id=workflow_id)

        return await self._execute_write_node(
            workflow_id=wf_uuid,
            tenant_id=tenant_id,
            bearer_token=bearer_token,
            state=state,
            started=started,
            step_index=next_step,
            harness_version=str(wf_row["harness_version"]),
            approver_sub=approver_sub,
            approver_comment=comment,
        )

    async def get_workflow(self, *, tenant_id: str, workflow_id: str) -> dict[str, Any]:
        wf_uuid = uuid.UUID(workflow_id)
        async with self.pool.acquire() as conn:
            wf = await conn.fetchrow(
                """
                SELECT workflow_id, tenant_id, workflow_type, status, input_payload,
                       result_payload, harness_version, total_cost_usd, total_latency_ms,
                       created_at, updated_at
                FROM workflows
                WHERE workflow_id = $1 AND tenant_id = $2
                """,
                wf_uuid,
                tenant_id,
            )
            if wf is None:
                raise PermissionError("Workflow not found for tenant")

            cps = await conn.fetch(
                """
                SELECT checkpoint_id, step_index, node_name, state_json, created_at
                FROM workflow_checkpoints
                WHERE workflow_id = $1 AND tenant_id = $2
                ORDER BY step_index ASC
                """,
                wf_uuid,
                tenant_id,
            )
            appr = await conn.fetchrow(
                """
                SELECT approval_id, policy_rule_id, reason, cited_evidence, proposed_action,
                       status, decided_by, decision_comment, decided_at, created_at
                FROM approval_requests
                WHERE workflow_id = $1 AND tenant_id = $2
                ORDER BY created_at DESC
                LIMIT 1
                """,
                wf_uuid,
                tenant_id,
            )

        def _parse_json(v: Any) -> Any:
            return json.loads(v) if isinstance(v, str) else v

        approval_obj = None
        if appr is not None:
            approval_obj = {
                "approval_id": str(appr["approval_id"]),
                "policy_rule_id": appr["policy_rule_id"],
                "reason": appr["reason"],
                "cited_evidence": _parse_json(appr["cited_evidence"]),
                "proposed_action": _parse_json(appr["proposed_action"]),
                "status": appr["status"],
                "decided_by": appr["decided_by"],
                "decision_comment": appr["decision_comment"],
                "decided_at": appr["decided_at"].astimezone(datetime.UTC).isoformat()
                if appr["decided_at"]
                else None,
                "created_at": appr["created_at"].astimezone(datetime.UTC).isoformat(),
            }

        return {
            "workflow_id": str(wf["workflow_id"]),
            "tenant_id": wf["tenant_id"],
            "workflow_type": wf["workflow_type"],
            "status": wf["status"],
            "input_payload": _parse_json(wf["input_payload"]),
            "result_payload": _parse_json(wf["result_payload"]),
            "harness_version": wf["harness_version"],
            "total_cost_usd": float(wf["total_cost_usd"]),
            "total_latency_ms": wf["total_latency_ms"],
            "created_at": wf["created_at"].astimezone(datetime.UTC).isoformat(),
            "updated_at": wf["updated_at"].astimezone(datetime.UTC).isoformat(),
            "checkpoints": [
                {
                    "checkpoint_id": cp["checkpoint_id"],
                    "step_index": cp["step_index"],
                    "node_name": cp["node_name"],
                    "created_at": cp["created_at"].astimezone(datetime.UTC).isoformat(),
                }
                for cp in cps
            ],
            "approval_request": approval_obj,
        }

    async def list_workflows(self, *, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT workflow_id, tenant_id, workflow_type, status, harness_version,
                       total_cost_usd, total_latency_ms, created_at, updated_at
                FROM workflows
                WHERE tenant_id = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                tenant_id,
                limit,
            )
        return [
            {
                "workflow_id": str(r["workflow_id"]),
                "tenant_id": r["tenant_id"],
                "workflow_type": r["workflow_type"],
                "status": r["status"],
                "harness_version": r["harness_version"],
                "total_cost_usd": float(r["total_cost_usd"]),
                "total_latency_ms": r["total_latency_ms"],
                "created_at": r["created_at"].astimezone(datetime.UTC).isoformat(),
                "updated_at": r["updated_at"].astimezone(datetime.UTC).isoformat(),
            }
            for r in rows
        ]

    async def list_approvals(
        self,
        *,
        tenant_id: str,
        status_filter: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        async with self.pool.acquire() as conn:
            if status_filter:
                rows = await conn.fetch(
                    """
                    SELECT approval_id, workflow_id, tenant_id, policy_rule_id, reason,
                           cited_evidence, proposed_action, status, decided_by,
                           decision_comment, decided_at, created_at
                    FROM approval_requests
                    WHERE tenant_id = $1 AND status = $2
                    ORDER BY created_at DESC
                    LIMIT $3
                    """,
                    tenant_id,
                    status_filter,
                    limit,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT approval_id, workflow_id, tenant_id, policy_rule_id, reason,
                           cited_evidence, proposed_action, status, decided_by,
                           decision_comment, decided_at, created_at
                    FROM approval_requests
                    WHERE tenant_id = $1
                    ORDER BY created_at DESC
                    LIMIT $2
                    """,
                    tenant_id,
                    limit,
                )

        def _parse_json(v: Any) -> Any:
            return json.loads(v) if isinstance(v, str) else v

        return [
            {
                "approval_id": str(r["approval_id"]),
                "workflow_id": str(r["workflow_id"]),
                "tenant_id": r["tenant_id"],
                "policy_rule_id": r["policy_rule_id"],
                "reason": r["reason"],
                "cited_evidence": _parse_json(r["cited_evidence"]),
                "proposed_action": _parse_json(r["proposed_action"]),
                "status": r["status"],
                "decided_by": r["decided_by"],
                "decision_comment": r["decision_comment"],
                "decided_at": r["decided_at"].astimezone(datetime.UTC).isoformat()
                if r["decided_at"]
                else None,
                "created_at": r["created_at"].astimezone(datetime.UTC).isoformat(),
            }
            for r in rows
        ]
