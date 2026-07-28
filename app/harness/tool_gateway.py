from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable
from uuid import uuid4

from sqlalchemy import select

from app.config import Settings
from app.db import Database
from app.models import ToolInvocation, utcnow
from app.services.domain import DomainError, TransientToolError


class ToolPolicyError(RuntimeError):
    pass


class ToolGateway:
    """Approval-aware, timeout-aware and idempotent write-tool gateway."""

    WRITE_TOOLS = {
        "rebook": "rebook_flight",
        "cancel": "cancel_booking",
        "assign_seat": "assign_seat",
        "compensation": "issue_compensation",
    }

    def __init__(self, database: Database, settings: Settings, domain: Any) -> None:
        self.database = database
        self.settings = settings
        self.domain = domain

    async def execute_write(
        self,
        *,
        run_id: str,
        task_id: str,
        operation_type: str,
        payload: dict[str, Any],
        approval_granted: bool,
    ) -> dict[str, Any]:
        if not approval_granted:
            raise ToolPolicyError("写操作缺少有效审批。")
        tool_name = self.WRITE_TOOLS.get(operation_type)
        if tool_name is None:
            raise ToolPolicyError(f"未注册的写操作：{operation_type}")

        operation_id = f"{run_id}:{task_id}:{tool_name}:v1"
        existing = self._load_existing(operation_id)
        if existing and existing["status"] == "succeeded":
            return {**existing["response"], "idempotent_replay": True}
        if existing and existing["status"] == "running":
            raise ToolPolicyError("相同写操作正在执行中。")

        invocation_id = existing["id"] if existing else f"tool_{uuid4().hex}"
        self._mark_running(
            invocation_id=invocation_id,
            operation_id=operation_id,
            run_id=run_id,
            task_id=task_id,
            tool_name=tool_name,
            payload=payload,
        )

        handler = self._handler(operation_type, payload, operation_id)
        attempts = 0
        while True:
            try:
                result = await asyncio.wait_for(handler(), timeout=self.settings.tool_timeout_seconds)
                self._mark_succeeded(invocation_id, result, attempts)
                return result
            except TransientToolError as exc:
                if attempts >= self.settings.max_tool_retries:
                    self._mark_failed(invocation_id, str(exc), attempts)
                    raise
                attempts += 1
                self._mark_retry(invocation_id, attempts, str(exc))
                await asyncio.sleep(min(2**attempts, 4))
            except asyncio.TimeoutError as exc:
                if attempts >= self.settings.max_tool_retries:
                    message = f"工具 {tool_name} 超时。"
                    self._mark_failed(invocation_id, message, attempts)
                    raise TransientToolError(message) from exc
                attempts += 1
                self._mark_retry(invocation_id, attempts, "timeout")
                await asyncio.sleep(min(2**attempts, 4))
            except (DomainError, ToolPolicyError) as exc:
                self._mark_failed(invocation_id, str(exc), attempts)
                raise
            except Exception as exc:
                self._mark_failed(invocation_id, str(exc), attempts)
                raise DomainError("工具执行发生未预期错误。") from exc

    def _handler(
        self, operation_type: str, payload: dict[str, Any], operation_id: str
    ) -> Callable[[], Awaitable[dict[str, Any]]]:
        if operation_type == "rebook":
            return lambda: self.domain.rebook_flight(
                payload["confirmation_number"], payload["new_flight_number"]
            )
        if operation_type == "cancel":
            return lambda: self.domain.cancel_booking(payload["confirmation_number"])
        if operation_type == "assign_seat":
            return lambda: self.domain.assign_seat(
                payload["confirmation_number"], payload["flight_number"], payload["seat"]
            )
        if operation_type == "compensation":
            return lambda: self.domain.issue_compensation(
                payload["confirmation_number"], payload["plan"], operation_id
            )
        raise ToolPolicyError(f"不支持的操作：{operation_type}")

    def _load_existing(self, operation_id: str) -> dict[str, Any] | None:
        with self.database.session() as session:
            item = session.scalar(
                select(ToolInvocation).where(ToolInvocation.operation_id == operation_id)
            )
            if item is None:
                return None
            try:
                response = json.loads(item.response_json or "{}")
            except json.JSONDecodeError:
                response = {}
            return {"id": item.id, "status": item.status, "response": response}

    def _mark_running(
        self,
        *,
        invocation_id: str,
        operation_id: str,
        run_id: str,
        task_id: str,
        tool_name: str,
        payload: dict[str, Any],
    ) -> None:
        with self.database.session() as session:
            item = session.get(ToolInvocation, invocation_id)
            if item is None:
                item = ToolInvocation(
                    id=invocation_id,
                    operation_id=operation_id,
                    run_id=run_id,
                    task_id=task_id,
                    agent_name="Action Executor Agent",
                    tool_name=tool_name,
                    request_json=json.dumps(payload, ensure_ascii=False, default=str),
                    response_json="{}",
                    status="running",
                    retry_count=0,
                )
                session.add(item)
            else:
                item.status = "running"
                item.error_message = None
                item.started_at = utcnow()

    def _mark_retry(self, invocation_id: str, attempts: int, message: str) -> None:
        with self.database.session() as session:
            item = session.get(ToolInvocation, invocation_id)
            if item:
                item.status = "retrying"
                item.retry_count = attempts
                item.error_message = message

    def _mark_succeeded(self, invocation_id: str, result: dict[str, Any], attempts: int) -> None:
        with self.database.session() as session:
            item = session.get(ToolInvocation, invocation_id)
            if item:
                item.status = "succeeded"
                item.retry_count = attempts
                item.response_json = json.dumps(result, ensure_ascii=False, default=str)
                item.error_message = None
                item.completed_at = utcnow()

    def _mark_failed(self, invocation_id: str, message: str, attempts: int) -> None:
        with self.database.session() as session:
            item = session.get(ToolInvocation, invocation_id)
            if item:
                item.status = "failed"
                item.retry_count = attempts
                item.error_message = message
                item.completed_at = utcnow()
