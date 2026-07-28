from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Awaitable, Callable

from app.agents.deterministic import (
    AgentResult,
    BaggageAgent,
    CompensationPlannerAgent,
    CustomerContextAgent,
    FlightInformationAgent,
    PolicyAgent,
    RebookingPlannerAgent,
    ReviewerAgent,
)
from app.agents.openai_runtime import OpenAICollaborationService
from app.agents.registry import AgentRegistry
from app.config import Settings
from app.db import Database
from app.harness.classifier import Classification, RequestClassifier
from app.harness.store import RunStore, parse_json
from app.harness.tool_gateway import ToolGateway
from app.schemas import ApprovalDecisionRequest, ChatRequest
from app.services.factory import create_domain_service


class HarnessRuntime:
    """Durable workflow coordinator around all agents and tools."""

    def __init__(self, database: Database, settings: Settings) -> None:
        self.database = database
        self.settings = settings
        self.store = RunStore(database)
        self.classifier = RequestClassifier()
        self.registry = AgentRegistry()
        self.domain = create_domain_service(database, settings)
        self.tool_gateway = ToolGateway(database, settings, self.domain)
        self.openai_collaboration = OpenAICollaborationService(settings)

        self.flight_agent = FlightInformationAgent()
        self.policy_agent = PolicyAgent()
        self.customer_agent = CustomerContextAgent()
        self.baggage_agent = BaggageAgent()
        self.rebooking_planner = RebookingPlannerAgent()
        self.compensation_planner = CompensationPlannerAgent()
        self.reviewer = ReviewerAgent()

    async def handle_chat(self, request: ChatRequest) -> dict[str, Any]:
        conversation_id = self.store.ensure_conversation(request.conversation_id)
        self.store.add_message(conversation_id, "user", request.message)
        classification = self.classifier.classify(request.message)
        confirmation_number, confirmation_source = self._resolve_confirmation_number(
            request.message, request.confirmation_number, classification
        )

        run = self.store.create_run(
            conversation_id=conversation_id,
            user_message=request.message,
            request_kind=classification.request_kind,
            risk_level=classification.risk_level,
            metadata={
                "intents": list(classification.intents),
                "classification_reason": classification.reason,
                "primary_domain": classification.primary_domain,
                "confirmation_number": confirmation_number,
                "confirmation_source": confirmation_source,
                "agent_mode": self.settings.agent_mode,
            },
        )
        self.store.set_run(run.id, status="running")

        try:
            if classification.request_kind == "out_of_scope":
                response = "抱歉，我只能处理航班、订单、座位、行李、退改签和延误赔偿等航空客服问题。"
                self.store.set_run(
                    run.id,
                    status="succeeded",
                    current_agent="Triage Agent",
                    final_response=response,
                )
            elif classification.request_kind == "simple" and not classification.requires_write:
                response = await self._run_simple(
                    run_id=run.id,
                    classification=classification,
                    confirmation_number=confirmation_number,
                )
                self.store.set_run(run.id, status="succeeded", final_response=response)
            else:
                response = await self._run_complex(
                    run_id=run.id,
                    user_message=request.message,
                    classification=classification,
                    confirmation_number=confirmation_number,
                )

            self.store.add_message(conversation_id, "assistant", response, run.id)
        except Exception as exc:
            response = f"任务执行失败：{exc}"
            self.store.set_run(
                run.id,
                status="failed",
                current_agent="Customer Service Supervisor",
                final_response=response,
                error_message=str(exc),
            )
            self.store.add_message(conversation_id, "assistant", response, run.id)

        return {
            "conversation_id": conversation_id,
            "response": response,
            "run": self.store.serialize_run(run.id),
        }

    async def _run_simple(
        self,
        *,
        run_id: str,
        classification: Classification,
        confirmation_number: str,
    ) -> str:
        intents = set(classification.intents)
        if "baggage" in intents:
            task = self.store.create_task(
                run_id=run_id,
                task_key="baggage_policy",
                title="查询行李政策",
                agent_name=self.baggage_agent.name,
                stage="read",
                sequence=10,
            )
            result = await self._execute_task(
                task.id,
                self.baggage_agent.name,
                lambda: self.baggage_agent.run(policy=self.domain.POLICIES["baggage"]),
            )
            self.store.set_run(run_id, current_agent=self.baggage_agent.name)
            return result.summary

        if "policy" in intents:
            policies = await self.domain.get_policies(classification.intents)
            task = self.store.create_task(
                run_id=run_id,
                task_key="policy_lookup",
                title="查询航空政策",
                agent_name=self.policy_agent.name,
                stage="read",
                sequence=10,
            )
            result = await self._execute_task(
                task.id,
                self.policy_agent.name,
                lambda: self.policy_agent.run(policies=policies),
            )
            self.store.set_run(run_id, current_agent=self.policy_agent.name)
            return result.summary

        booking = await self.domain.get_booking(confirmation_number)
        flights = await self.domain.get_itinerary_flights(confirmation_number)
        task = self.store.create_task(
            run_id=run_id,
            task_key="flight_status",
            title="查询航班状态",
            agent_name=self.flight_agent.name,
            stage="read",
            sequence=10,
            input_data={"confirmation_number": confirmation_number},
        )
        result = await self._execute_task(
            task.id,
            self.flight_agent.name,
            lambda: self.flight_agent.run(booking=booking, flights=flights, alternatives=[]),
        )
        self.store.set_run(run_id, current_agent=self.flight_agent.name)
        details = []
        for flight in flights:
            details.append(
                f"{flight['flight_number']}：{flight['status']}，"
                f"延误 {flight['delay_minutes']} 分钟，登机口 {flight.get('gate') or '待定'}"
            )
        return result.summary + ("\n" + "\n".join(details) if details else "")

    async def _run_complex(
        self,
        *,
        run_id: str,
        user_message: str,
        classification: Classification,
        confirmation_number: str,
    ) -> str:
        self.store.set_run(run_id, current_agent="Customer Service Supervisor")

        customer_task = self.store.create_task(
            run_id=run_id,
            task_key="collect_customer_context",
            title="读取订单与客户上下文",
            agent_name=self.customer_agent.name,
            stage="read",
            sequence=10,
            input_data={"confirmation_number": confirmation_number},
        )
        flight_task = self.store.create_task(
            run_id=run_id,
            task_key="inspect_flights",
            title="分析航班、延误和替代方案",
            agent_name=self.flight_agent.name,
            stage="read",
            sequence=20,
            input_data={"confirmation_number": confirmation_number},
        )
        policy_task = self.store.create_task(
            run_id=run_id,
            task_key="check_policies",
            title="查询相关业务政策",
            agent_name=self.policy_agent.name,
            stage="read",
            sequence=30,
            input_data={"intents": list(classification.intents)},
        )

        async def customer_work() -> AgentResult:
            booking = await self.domain.get_booking(confirmation_number)
            return await self.customer_agent.run(booking=booking)

        async def flight_work() -> AgentResult:
            booking = await self.domain.get_booking(confirmation_number)
            flights = await self.domain.get_itinerary_flights(confirmation_number)
            alternatives: list[dict[str, Any]] = []
            if flights:
                target = flights[-1]
                alternatives = await self.domain.search_alternatives(
                    target["origin"], target["destination"]
                )
                alternatives = [
                    item for item in alternatives if item["flight_number"] != target["flight_number"]
                ]
            return await self.flight_agent.run(
                booking=booking, flights=flights, alternatives=alternatives
            )

        async def policy_work() -> AgentResult:
            policies = await self.domain.get_policies(classification.intents)
            return await self.policy_agent.run(policies=policies)

        customer_result, flight_result, policy_result = await asyncio.gather(
            self._execute_task(customer_task.id, self.customer_agent.name, customer_work),
            self._execute_task(flight_task.id, self.flight_agent.name, flight_work),
            self._execute_task(policy_task.id, self.policy_agent.name, policy_work),
        )

        booking = customer_result.data.get("booking")
        flights = flight_result.data.get("flights", [])
        alternatives = flight_result.data.get("alternatives", [])
        policies = policy_result.data.get("policies", {})
        facts = {
            "booking": booking,
            "flights": flights,
            "alternatives": alternatives,
            "policies": policies,
        }

        if booking is None and classification.requires_write:
            response = "未找到可执行操作的订单。请提供有效确认号后重试。"
            self.store.set_run(
                run_id,
                status="failed",
                current_agent=self.customer_agent.name,
                final_response=response,
                error_message="booking_not_found",
            )
            return response

        proposed_actions: list[dict[str, Any]] = []
        summaries = [customer_result.summary, flight_result.summary, policy_result.summary]
        next_sequence = 40
        intents = set(classification.intents)

        if booking and ("rebook" in intents or "disruption" in intents):
            planner_task = self.store.create_task(
                run_id=run_id,
                task_key="plan_rebooking",
                title="生成改签方案",
                agent_name=self.rebooking_planner.name,
                stage="plan",
                sequence=next_sequence,
                dependencies=["collect_customer_context", "inspect_flights", "check_policies"],
            )
            next_sequence += 10
            planner_result = await self._execute_task(
                planner_task.id,
                self.rebooking_planner.name,
                lambda: self.rebooking_planner.run(
                    booking=booking, alternatives=alternatives
                ),
            )
            summaries.append(planner_result.summary)
            recommended = planner_result.data.get("recommended")
            if recommended:
                proposed_actions.append(
                    {
                        "type": "rebook",
                        "confirmation_number": confirmation_number,
                        "new_flight_number": recommended["flight_number"],
                        "description": f"改签到 {recommended['flight_number']}",
                    }
                )

        if booking and "cancel" in intents:
            proposed_actions.append(
                {
                    "type": "cancel",
                    "confirmation_number": confirmation_number,
                    "description": f"取消订单 {confirmation_number}",
                }
            )

        target_flight_number: str | None = None
        rebook_action = next((a for a in proposed_actions if a["type"] == "rebook"), None)
        if rebook_action:
            target_flight_number = rebook_action["new_flight_number"]
        elif booking and booking.get("itinerary"):
            target_flight_number = booking["itinerary"][-1]

        if booking and "seat" in intents and target_flight_number:
            seat = "1A" if self._contains_any(user_message, ("前排", "医疗", "front row", "medical")) else "14A"
            proposed_actions.append(
                {
                    "type": "assign_seat",
                    "confirmation_number": confirmation_number,
                    "flight_number": target_flight_number,
                    "seat": seat,
                    "description": f"将 {target_flight_number} 的座位调整为 {seat}",
                }
            )

        if booking and ("compensation" in intents or "disruption" in intents):
            delay_minutes = max((item.get("delay_minutes", 0) for item in flights), default=0)
            compensation_task = self.store.create_task(
                run_id=run_id,
                task_key="plan_compensation",
                title="生成延误支持与赔偿方案",
                agent_name=self.compensation_planner.name,
                stage="plan",
                sequence=next_sequence,
                dependencies=["inspect_flights", "check_policies"],
            )
            next_sequence += 10
            compensation_result = await self._execute_task(
                compensation_task.id,
                self.compensation_planner.name,
                lambda: self.compensation_planner.run(
                    delay_minutes=delay_minutes,
                    policies=policies,
                    confirmation_number=confirmation_number,
                ),
            )
            summaries.append(compensation_result.summary)
            plan = compensation_result.data.get("plan", {})
            if plan.get("eligible"):
                proposed_actions.append(
                    {
                        "type": "compensation",
                        "confirmation_number": confirmation_number,
                        "plan": plan,
                        "description": "创建酒店、餐食、交通与旅行金支持工单",
                    }
                )

        review_task = self.store.create_task(
            run_id=run_id,
            task_key="pre_execution_review",
            title="执行前独立审核",
            agent_name=self.reviewer.name,
            stage="verify",
            sequence=next_sequence,
            dependencies=["collect_customer_context", "inspect_flights", "check_policies"],
        )
        next_sequence += 10
        review_result = await self._execute_task(
            review_task.id,
            self.reviewer.name,
            lambda: self.reviewer.run(facts=facts, proposed_actions=proposed_actions),
        )
        summaries.append(review_result.summary)
        if not review_result.data.get("approved", False):
            response = "方案审核未通过：" + "；".join(review_result.data.get("issues", []))
            self.store.set_run(
                run_id,
                status="failed",
                current_agent=self.reviewer.name,
                final_response=response,
                error_message="pre_execution_review_failed",
            )
            return response

        run_model = self.store.run_model(run_id)
        session_id = run_model.conversation_id if run_model else run_id
        advice = await self.openai_collaboration.advise(
            user_message=user_message,
            facts=facts,
            session_id=session_id,
        )
        if advice:
            collaboration_task = self.store.create_task(
                run_id=run_id,
                task_key="openai_multi_agent_advice",
                title="OpenAI Supervisor 多 Agent 协作分析",
                agent_name="Customer Service Supervisor",
                stage="collaborate",
                sequence=next_sequence,
                dependencies=["collect_customer_context", "inspect_flights", "check_policies"],
                status="succeeded",
            )
            self.store.set_task(collaboration_task.id, status="succeeded", output=advice.model_dump())
            self.store.set_run(run_id, metadata_patch={"openai_collaboration": True})
            summaries.append(advice.summary)
            next_sequence += 10
        else:
            self.store.set_run(run_id, metadata_patch={"openai_collaboration": False})

        if not proposed_actions:
            response = self._compose_information_response(summaries)
            self.store.set_run(
                run_id,
                status="succeeded",
                current_agent="Customer Service Supervisor",
                final_response=response,
            )
            return response

        approval_descriptions: list[str] = []
        previous_task_key = "pre_execution_review"
        for index, action in enumerate(proposed_actions, start=1):
            task_key = f"execute_{action['type']}_{index}"
            execute_task = self.store.create_task(
                run_id=run_id,
                task_key=task_key,
                title=action["description"],
                agent_name="Action Executor Agent",
                stage="execute",
                sequence=next_sequence,
                dependencies=[previous_task_key],
                input_data=action,
                status="waiting_approval",
            )
            next_sequence += 10
            self.store.create_approval(
                run_id=run_id,
                task_id=execute_task.id,
                operation_type=action["type"],
                payload=action,
                requested_by="Customer Service Supervisor",
            )
            approval_descriptions.append(action["description"])
            previous_task_key = task_key

        response = (
            "已完成多 Agent 查询、规划和预审核。以下写操作需要审批后才会执行：\n"
            + "\n".join(f"{index}. {text}" for index, text in enumerate(approval_descriptions, start=1))
            + "\n请在审批面板中逐项批准或拒绝。"
        )
        self.store.set_run(
            run_id,
            status="waiting_approval",
            current_agent="Action Executor Agent",
            final_response=response,
        )
        return response

    async def decide_approval(
        self, approval_id: str, request: ApprovalDecisionRequest
    ) -> dict[str, Any]:
        approval = self.store.get_approval(approval_id)
        if approval is None:
            raise KeyError("审批记录不存在。")
        run_before = self.store.run_model(approval.run_id)
        if run_before is None:
            raise KeyError("运行记录不存在。")
        if run_before.status in {"succeeded", "failed", "cancelled"}:
            return self.store.serialize_run(run_before.id)

        self.store.decide_approval(
            approval_id,
            decision=request.decision,
            decided_by=request.decided_by,
            rejection_reason=request.rejection_reason,
        )
        approvals = self.store.approvals_for_run(approval.run_id)
        if any(item.status == "pending" for item in approvals):
            return self.store.serialize_run(approval.run_id)

        return await self._resume_after_approvals(approval.run_id, approvals)

    async def _resume_after_approvals(self, run_id: str, approvals: list[Any]) -> dict[str, Any]:
        run = self.store.run_model(run_id)
        if run is None:
            raise KeyError("运行记录不存在。")
        if run.status in {"succeeded", "failed", "cancelled"}:
            return self.store.serialize_run(run_id)

        self.store.set_run(run_id, status="running", current_agent="Action Executor Agent")
        execution_summaries: list[str] = []
        failed = False
        approved_count = 0
        rejected_count = 0
        blocked_count = 0

        for approval in approvals:
            payload = parse_json(approval.payload_json, {})
            if approval.status == "rejected":
                rejected_count += 1
                self.store.set_task(
                    approval.task_id,
                    status="cancelled",
                    output={"rejected": True, "reason": approval.rejection_reason},
                )
                execution_summaries.append(f"已拒绝：{payload.get('description', approval.operation_type)}")
                continue

            approved_count += 1
            block_reason = await self._write_dependency_block_reason(
                approval.operation_type, payload
            )
            if block_reason:
                blocked_count += 1
                self.store.set_task(
                    approval.task_id,
                    status="cancelled",
                    output={"blocked": True, "reason": block_reason},
                )
                execution_summaries.append(
                    f"未执行：{payload.get('description', approval.operation_type)}，原因：{block_reason}"
                )
                continue

            self.store.set_task(approval.task_id, status="running")
            try:
                result = await self.tool_gateway.execute_write(
                    run_id=run_id,
                    task_id=approval.task_id,
                    operation_type=approval.operation_type,
                    payload=payload,
                    approval_granted=True,
                )
                self.store.set_task(approval.task_id, status="succeeded", output=result)
                execution_summaries.append(f"执行成功：{payload.get('description', approval.operation_type)}")
            except Exception as exc:
                failed = True
                self.store.set_task(
                    approval.task_id,
                    status="failed",
                    output={"success": False},
                    error_message=str(exc),
                )
                execution_summaries.append(
                    f"执行失败：{payload.get('description', approval.operation_type)}，原因：{exc}"
                )
                break

        verify_task = self.store.get_task_by_key(run_id, "post_execution_review")
        if verify_task is None:
            verify_task = self.store.create_task(
                run_id=run_id,
                task_key="post_execution_review",
                title="核验业务状态与执行结果",
                agent_name=self.reviewer.name,
                stage="verify",
                sequence=900,
                dependencies=["pre_execution_review"],
            )

        self.store.set_task(verify_task.id, status="running")
        metadata = parse_json(run.metadata_json, {})
        confirmation_number = metadata.get("confirmation_number", "LL0EZ6")
        current_booking = await self.domain.get_booking(confirmation_number)
        invocation_states = self.store.serialize_run(run_id)["tool_invocations"]
        review_output = {
            "booking": current_booking,
            "tool_invocations": invocation_states,
            "approved_count": approved_count,
            "rejected_count": rejected_count,
            "blocked_count": blocked_count,
            "consistent": not failed,
        }
        self.store.set_task(
            verify_task.id,
            status="succeeded" if not failed else "failed",
            output=review_output,
            error_message="工具执行失败，需人工处理。" if failed else None,
        )

        if failed:
            final = "部分操作执行失败，系统已停止后续写操作：\n" + "\n".join(execution_summaries)
            self.store.set_run(
                run_id,
                status="failed",
                current_agent=self.reviewer.name,
                final_response=final,
                error_message="post_execution_failure",
            )
        elif not any(item["status"] == "succeeded" for item in invocation_states):
            final = "没有任何写操作实际执行，业务数据未被修改。\n" + "\n".join(execution_summaries)
            self.store.set_run(
                run_id,
                status="cancelled",
                current_agent=self.reviewer.name,
                final_response=final,
            )
        else:
            final = "审批流程已完成，Reviewer 已核验执行结果：\n" + "\n".join(execution_summaries)
            if rejected_count:
                final += f"\n另有 {rejected_count} 项操作被拒绝，未执行。"
            if blocked_count:
                final += f"\n另有 {blocked_count} 项操作因前置条件不满足而未执行。"
            self.store.set_run(
                run_id,
                status="succeeded",
                current_agent="Customer Service Supervisor",
                final_response=final,
            )

        self.store.add_message(run.conversation_id, "assistant", final, run_id)
        return self.store.serialize_run(run_id)


    async def _write_dependency_block_reason(
        self, operation_type: str, payload: dict[str, Any]
    ) -> str | None:
        """Revalidate business preconditions immediately before each write.

        Approvals can be decided independently. A later action must not run merely
        because it was approved when an earlier prerequisite was rejected.
        """

        confirmation_number = payload.get("confirmation_number")
        if not confirmation_number:
            return "缺少订单确认号"
        booking = await self.domain.get_booking(confirmation_number)
        if booking is None:
            return "订单不存在"

        if operation_type in {"rebook", "cancel", "assign_seat"} and booking.get("status") != "active":
            return f"订单状态 {booking.get('status')} 不允许执行该操作"

        if operation_type == "assign_seat":
            target = payload.get("flight_number")
            if target not in booking.get("itinerary", []):
                return "目标航班不在当前订单行程中；其依赖的改签可能未获批准或未成功"

        return None

    async def _execute_task(
        self,
        task_id: str,
        agent_name: str,
        work: Callable[[], Awaitable[AgentResult]],
    ) -> AgentResult:
        self.store.set_task(task_id, status="running")
        try:
            result = await work()
            self.store.set_task(
                task_id,
                status="succeeded",
                output={"summary": result.summary, **result.data},
            )
            return result
        except Exception as exc:
            self.store.set_task(task_id, status="failed", error_message=str(exc))
            raise RuntimeError(f"{agent_name} 执行失败：{exc}") from exc

    def _resolve_confirmation_number(
        self,
        message: str,
        explicit: str | None,
        classification: Classification,
    ) -> tuple[str, str]:
        if explicit:
            return explicit.upper(), "request_field"
        matches = re.findall(r"\b[A-Z0-9]{6,8}\b", message.upper())
        for match in matches:
            if match in {"LL0EZ6", "IRROPS1"}:
                return match, "message"
        if "disruption" in classification.intents or "compensation" in classification.intents:
            return "IRROPS1", "demo_default"
        return "LL0EZ6", "demo_default"

    @staticmethod
    def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
        lowered = text.lower()
        return any(term.lower() in lowered for term in terms)

    @staticmethod
    def _compose_information_response(summaries: list[str]) -> str:
        cleaned = [item for item in summaries if item]
        return "多 Agent 协作结果：\n" + "\n".join(f"- {item}" for item in cleaned)
