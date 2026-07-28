from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class AgentDefinition:
    name: str
    role: str
    access: str
    collaboration_mode: str
    tools: tuple[str, ...]


class AgentRegistry:
    """Central source of truth for agent roles and tool permissions."""

    def __init__(self) -> None:
        definitions = [
            AgentDefinition(
                name="Triage Agent",
                role="识别意图、风险和复杂度；简单请求交给专业 Agent，复杂请求交给 Supervisor。",
                access="ROUTE_ONLY",
                collaboration_mode="handoff",
                tools=(),
            ),
            AgentDefinition(
                name="Customer Service Supervisor",
                role="拆分复杂任务、协调专业 Agent、合并方案并生成最终答复。",
                access="ORCHESTRATE",
                collaboration_mode="agents_as_tools",
                tools=("flight_expert", "policy_expert", "customer_expert", "review_expert"),
            ),
            AgentDefinition(
                name="Flight Information Agent",
                role="查询航班状态、延误、转机风险和替代航班。",
                access="READ_ONLY",
                collaboration_mode="specialist",
                tools=("get_flight_status", "search_alternative_flights"),
            ),
            AgentDefinition(
                name="Policy Agent",
                role="查询退改签、延误赔偿、住宿、餐食和行李政策。",
                access="READ_ONLY",
                collaboration_mode="specialist",
                tools=("search_policy",),
            ),
            AgentDefinition(
                name="Customer Context Agent",
                role="查询订单、行程、座位和客户上下文。",
                access="READ_ONLY",
                collaboration_mode="specialist",
                tools=("get_booking",),
            ),
            AgentDefinition(
                name="Baggage Agent",
                role="处理行李状态与行李政策，修复原项目中 Prompt 引用但未注册的问题。",
                access="READ_ONLY",
                collaboration_mode="specialist",
                tools=("search_policy",),
            ),
            AgentDefinition(
                name="Rebooking Planner Agent",
                role="比较替代航班并生成结构化改签方案，不直接修改订单。",
                access="PLAN_ONLY",
                collaboration_mode="planner",
                tools=(),
            ),
            AgentDefinition(
                name="Compensation Planner Agent",
                role="依据延误和政策生成住宿、餐食及赔偿建议，不直接发放权益。",
                access="PLAN_ONLY",
                collaboration_mode="planner",
                tools=(),
            ),
            AgentDefinition(
                name="Action Executor Agent",
                role="在审批通过后执行改签、取消、座位和赔偿写操作。",
                access="WRITE_AFTER_APPROVAL",
                collaboration_mode="executor",
                tools=("rebook_flight", "cancel_booking", "assign_seat", "issue_compensation"),
            ),
            AgentDefinition(
                name="Reviewer Agent",
                role="检查方案、审批和实际工具结果是否一致。",
                access="READ_ONLY",
                collaboration_mode="reviewer",
                tools=("get_booking", "get_flight_status"),
            ),
        ]
        self._definitions = {item.name: item for item in definitions}

    def get(self, name: str) -> AgentDefinition:
        return self._definitions[name]

    def list_public(self) -> list[dict[str, object]]:
        return [
            {
                **asdict(item),
                "tools": list(item.tools),
            }
            for item in self._definitions.values()
        ]
