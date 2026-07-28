from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class AgentResult:
    agent_name: str
    summary: str
    data: dict[str, Any]


class FlightInformationAgent:
    name = "Flight Information Agent"

    async def run(self, *, booking: dict[str, Any] | None, flights: list[dict[str, Any]], alternatives: list[dict[str, Any]]) -> AgentResult:
        if not flights:
            return AgentResult(self.name, "未找到可用于分析的航班。", {"flights": [], "alternatives": alternatives})
        delayed = [f for f in flights if f.get("delay_minutes", 0) > 0]
        if delayed:
            first = delayed[0]
            summary = f"航班 {first['flight_number']} 延误 {first['delay_minutes']} 分钟，存在后续衔接风险。"
        else:
            first = flights[0]
            summary = f"航班 {first['flight_number']} 当前状态为 {first['status']}，登机口 {first.get('gate') or '待定'}。"
        return AgentResult(
            self.name,
            summary,
            {"booking": booking, "flights": flights, "alternatives": alternatives},
        )


class PolicyAgent:
    name = "Policy Agent"

    async def run(self, *, policies: dict[str, str]) -> AgentResult:
        summary = "；".join(policies.values()) if policies else "未匹配到具体政策。"
        return AgentResult(self.name, summary, {"policies": policies})


class CustomerContextAgent:
    name = "Customer Context Agent"

    async def run(self, *, booking: dict[str, Any] | None) -> AgentResult:
        if booking is None:
            return AgentResult(self.name, "未找到订单，请提供确认号。", {"booking": None})
        return AgentResult(
            self.name,
            f"已读取订单 {booking['confirmation_number']}，当前状态为 {booking['status']}。",
            {"booking": booking},
        )


class BaggageAgent:
    name = "Baggage Agent"

    async def run(self, *, policy: str) -> AgentResult:
        return AgentResult(self.name, policy, {"policy": policy})


class RebookingPlannerAgent:
    name = "Rebooking Planner Agent"

    async def run(self, *, booking: dict[str, Any], alternatives: list[dict[str, Any]]) -> AgentResult:
        available = [f for f in alternatives if f.get("seats_available", 0) > 0]
        available.sort(key=lambda item: item["departure_at"])
        if not available:
            return AgentResult(self.name, "没有可用的替代航班。", {"recommended": None})
        recommended = available[0]
        return AgentResult(
            self.name,
            f"建议改签到 {recommended['flight_number']}，这是当前最早且有余座的替代航班。",
            {
                "recommended": recommended,
                "confirmation_number": booking["confirmation_number"],
                "requires_approval": True,
            },
        )


class CompensationPlannerAgent:
    name = "Compensation Planner Agent"

    async def run(self, *, delay_minutes: int, policies: dict[str, str], confirmation_number: str) -> AgentResult:
        eligible = delay_minutes >= 180
        plan = {
            "eligible": eligible,
            "hotel": eligible,
            "meal": eligible,
            "ground_transport": eligible,
            "travel_credit": 100 if eligible else 0,
            "confirmation_number": confirmation_number,
            "requires_approval": eligible,
        }
        if eligible:
            summary = "延误超过 3 小时，建议提供酒店、餐食、地面交通及 100 美元等值旅行金。"
        else:
            summary = "当前延误时长未达到演示政策中的住宿与餐食支持门槛。"
        return AgentResult(self.name, summary, {"plan": plan, "policies": policies})


class ReviewerAgent:
    name = "Reviewer Agent"

    async def run(self, *, facts: dict[str, Any], proposed_actions: list[dict[str, Any]]) -> AgentResult:
        issues: list[str] = []
        booking = facts.get("booking")
        if proposed_actions and booking is None:
            issues.append("存在写操作，但未找到订单。")
        for action in proposed_actions:
            if action.get("type") == "rebook" and not action.get("new_flight_number"):
                issues.append("改签方案缺少目标航班。")
            if action.get("type") == "assign_seat" and not action.get("seat"):
                issues.append("座位方案缺少目标座位。")
        return AgentResult(
            self.name,
            "预审核通过。" if not issues else "预审核发现问题：" + "；".join(issues),
            {"approved": not issues, "issues": issues},
        )
