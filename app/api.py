from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.harness.runtime import HarnessRuntime
from app.schemas import ApprovalDecisionRequest, ChatRequest, ChatResponse, HealthResponse, RunOut


router = APIRouter(prefix="/api")


def get_runtime(request: Request) -> HarnessRuntime:
    return request.app.state.runtime


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request) -> dict[str, Any]:
    return await get_runtime(request).handle_chat(payload)


@router.get("/runs", response_model=list[RunOut])
def list_runs(request: Request, limit: int = Query(default=30, ge=1, le=100)) -> list[dict[str, Any]]:
    return get_runtime(request).store.list_runs(limit)


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        return get_runtime(request).store.serialize_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/conversations/{conversation_id}/messages")
def get_messages(conversation_id: str, request: Request) -> list[dict[str, Any]]:
    return get_runtime(request).store.messages_for_conversation(conversation_id)


@router.post("/approvals/{approval_id}/decision", response_model=RunOut)
async def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    request: Request,
) -> dict[str, Any]:
    try:
        return await get_runtime(request).decide_approval(approval_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/agents")
def list_agents(request: Request) -> list[dict[str, Any]]:
    return get_runtime(request).registry.list_public()


@router.get("/demo-data")
def demo_data() -> dict[str, Any]:
    return {
        "confirmation_numbers": ["LL0EZ6", "IRROPS1"],
        "examples": [
            "查询确认号 LL0EZ6 的航班状态和登机口。",
            "确认号 IRROPS1 的航班延误导致错过转机，请改签到最早航班，安排酒店和餐食，并把座位调整到前排。",
            "请取消确认号 LL0EZ6 的航班。",
            "航空公司的行李政策是什么？",
        ],
    }


@router.get("/metrics")
def metrics(request: Request) -> dict[str, Any]:
    return get_runtime(request).store.metrics()


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> dict[str, Any]:
    runtime = get_runtime(request)
    try:
        domain_status = await runtime.domain.health()
        domain = "ok"
        database = domain_status.get("database", "ok")
        overall = "healthy"
    except Exception as exc:
        domain = f"unavailable: {exc}"
        database = "ok"
        overall = "degraded"
    return {
        "status": overall,
        "agent_mode": runtime.settings.agent_mode,
        "openai_collaboration_ready": runtime.openai_collaboration.enabled,
        "domain_backend": runtime.settings.domain_backend,
        "database": database,
        "domain": domain,
    }
