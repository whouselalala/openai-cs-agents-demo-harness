from __future__ import annotations

import json
import os
from importlib.util import find_spec
from typing import Any

from app.config import Settings
from app.schemas import SupervisorAdvice


class OpenAICollaborationService:
    """Optional OpenAI Agents SDK manager pattern.

    The deterministic Harness remains the source of truth for tasks, approvals and
    writes. The LLM collaboration layer only analyses already-fetched facts and
    enriches the proposed response. This keeps the application runnable without an
    API key and prevents an LLM from bypassing approval or idempotency controls.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return (
            self.settings.agent_mode == "openai"
            and bool(os.getenv("OPENAI_API_KEY"))
            and find_spec("agents") is not None
        )

    async def advise(
        self, *, user_message: str, facts: dict[str, Any], session_id: str
    ) -> SupervisorAdvice | None:
        if not self.enabled:
            return None

        if not self.settings.enable_tracing:
            os.environ.setdefault("OPENAI_AGENTS_DISABLE_TRACING", "1")

        try:
            from agents import Agent, Runner, SQLiteSession
        except ImportError:
            return None

        model = self.settings.openai_model
        flight_agent = Agent(
            name="Flight Information Agent",
            model=model,
            instructions=(
                "你是只读航班分析专家。只能使用输入中提供的事实，分析延误、转机风险和替代航班。"
                "禁止声称已执行改签。输出简洁中文。"
            ),
        )
        policy_agent = Agent(
            name="Policy Agent",
            model=model,
            instructions=(
                "你是航空政策专家。只能依据输入事实解释退改签、住宿、餐食和赔偿政策。"
                "禁止承诺未获批准的权益。输出简洁中文。"
            ),
        )
        customer_agent = Agent(
            name="Customer Context Agent",
            model=model,
            instructions=(
                "你是只读客户上下文专家。检查订单、行程和座位事实，指出缺失信息。"
                "不要输出未提供的个人信息。"
            ),
        )
        reviewer_agent = Agent(
            name="Reviewer Agent",
            model=model,
            instructions=(
                "你是独立审核专家。检查方案是否与给定事实一致，重点发现虚假执行声明、"
                "审批绕过、信息缺失和相互矛盾。"
            ),
        )

        supervisor = Agent(
            name="Customer Service Supervisor",
            model=model,
            instructions=(
                "你负责协调多个航空客服专家。必须按需调用专家工具，综合事实输出结构化建议。"
                "任何改签、取消、座位修改和赔偿都只能写成待审批建议，绝不能声称已经执行。"
                "事实不足时明确指出，不得编造。"
            ),
            tools=[
                flight_agent.as_tool(
                    tool_name="flight_expert",
                    tool_description="分析航班、延误、连接风险与替代航班。",
                ),
                policy_agent.as_tool(
                    tool_name="policy_expert",
                    tool_description="分析退改签、住宿、餐食和赔偿政策。",
                ),
                customer_agent.as_tool(
                    tool_name="customer_expert",
                    tool_description="检查订单、行程、座位和客户上下文。",
                ),
                reviewer_agent.as_tool(
                    tool_name="review_expert",
                    tool_description="审核建议是否与事实一致并识别风险。",
                ),
            ],
            output_type=SupervisorAdvice,
        )

        prompt = (
            "用户请求：\n"
            f"{user_message}\n\n"
            "Harness 已获取的可信事实：\n"
            f"{json.dumps(facts, ensure_ascii=False, default=str)}"
        )
        try:
            session = SQLiteSession(session_id, self.settings.openai_session_db_path)
            result = await Runner.run(supervisor, prompt, session=session)
            output = result.final_output
            if isinstance(output, SupervisorAdvice):
                return output
            return SupervisorAdvice.model_validate(output)
        except Exception:
            # The deterministic path is intentionally a safe fallback.
            return None
