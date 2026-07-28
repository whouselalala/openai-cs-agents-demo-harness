from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Classification:
    request_kind: str
    risk_level: str
    primary_domain: str
    intents: tuple[str, ...]
    requires_write: bool
    reason: str


class RequestClassifier:
    """Deterministic first-line classifier used before any LLM invocation."""

    AIRLINE_TERMS = {
        "flight", "航班", "机票", "登机", "机场", "座位", "行李", "改签", "退票", "取消",
        "延误", "转机", "酒店", "餐食", "赔偿", "补偿", "booking", "seat", "baggage",
        "delay", "cancel", "rebook", "refund", "compensation", "gate",
    }
    INTENT_TERMS = {
        "flight_status": {"状态", "几点", "起飞", "到达", "登机口", "status", "gate", "depart"},
        "rebook": {"改签", "换航班", "最早航班", "rebook", "alternative flight"},
        "cancel": {"取消", "退票", "cancel", "refund"},
        "seat": {"座位", "前排", "靠窗", "靠过道", "seat", "front row", "aisle", "window"},
        "compensation": {"赔偿", "补偿", "酒店", "餐食", "交通", "compensation", "hotel", "meal"},
        "baggage": {"行李", "baggage", "luggage"},
        "policy": {"政策", "规定", "条件", "policy", "rule"},
        "disruption": {"延误", "错过转机", "中断", "delayed", "missed connection", "disruption"},
    }
    WRITE_INTENTS = {"rebook", "cancel", "seat", "compensation"}

    def classify(self, message: str) -> Classification:
        normalized = re.sub(r"\s+", " ", message.lower()).strip()
        airline_related = any(term in normalized for term in self.AIRLINE_TERMS)
        intents = tuple(
            name for name, terms in self.INTENT_TERMS.items() if any(term in normalized for term in terms)
        )

        if not airline_related:
            return Classification(
                request_kind="out_of_scope",
                risk_level="low",
                primary_domain="general",
                intents=intents,
                requires_write=False,
                reason="请求未包含航空客服相关意图。",
            )

        requires_write = any(intent in self.WRITE_INTENTS for intent in intents)
        high_risk = any(intent in {"rebook", "cancel", "compensation"} for intent in intents)
        complex_markers = {
            "同时", "并且", "以及", "然后", "导致", "错过转机", "住宿", "餐食", "and", "also", "missed connection"
        }
        is_complex = (
            len(set(intents)) >= 3
            or "disruption" in intents
            or sum(marker in normalized for marker in complex_markers) >= 2
        )

        if high_risk:
            kind = "high_risk" if not is_complex else "complex"
            risk = "high"
        elif is_complex:
            kind = "complex"
            risk = "medium"
        else:
            kind = "simple"
            risk = "medium" if requires_write else "low"

        primary = intents[0] if intents else "flight_status"
        return Classification(
            request_kind=kind,
            risk_level=risk,
            primary_domain=primary,
            intents=intents,
            requires_write=requires_write,
            reason=f"识别到意图：{', '.join(intents) if intents else 'flight_status'}。",
        )
