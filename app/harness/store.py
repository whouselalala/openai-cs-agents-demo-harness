from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.db import Database
from app.models import AgentRun, AgentTask, Approval, Conversation, Message, ToolInvocation, utcnow


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def parse_json(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


class RunStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    def ensure_conversation(self, conversation_id: str | None) -> str:
        resolved = conversation_id or new_id("conv")
        with self.database.session() as session:
            conversation = session.get(Conversation, resolved)
            if conversation is None:
                session.add(Conversation(id=resolved))
            else:
                conversation.updated_at = utcnow()
        return resolved

    def add_message(self, conversation_id: str, role: str, content: str, run_id: str | None = None) -> str:
        message_id = new_id("msg")
        with self.database.session() as session:
            session.add(
                Message(
                    id=message_id,
                    conversation_id=conversation_id,
                    run_id=run_id,
                    role=role,
                    content=content,
                )
            )
            conversation = session.get(Conversation, conversation_id)
            if conversation:
                conversation.updated_at = utcnow()
        return message_id

    def create_run(
        self,
        *,
        conversation_id: str,
        user_message: str,
        request_kind: str,
        risk_level: str,
        metadata: dict[str, Any],
    ) -> AgentRun:
        run = AgentRun(
            id=new_id("run"),
            conversation_id=conversation_id,
            user_message=user_message,
            request_kind=request_kind,
            risk_level=risk_level,
            status="pending",
            current_agent="Triage Agent",
            metadata_json=json.dumps(metadata, ensure_ascii=False, default=str),
        )
        with self.database.session() as session:
            session.add(run)
        return run

    def set_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        current_agent: str | None = None,
        final_response: str | None = None,
        error_message: str | None = None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> None:
        with self.database.session() as session:
            run = session.get(AgentRun, run_id)
            if run is None:
                raise KeyError(f"Run not found: {run_id}")
            if status is not None:
                run.status = status
            if current_agent is not None:
                run.current_agent = current_agent
            if final_response is not None:
                run.final_response = final_response
            if error_message is not None:
                run.error_message = error_message
            if metadata_patch:
                metadata = parse_json(run.metadata_json, {})
                metadata.update(metadata_patch)
                run.metadata_json = json.dumps(metadata, ensure_ascii=False, default=str)
            run.updated_at = utcnow()

    def create_task(
        self,
        *,
        run_id: str,
        task_key: str,
        title: str,
        agent_name: str,
        stage: str,
        sequence: int,
        dependencies: list[str] | None = None,
        input_data: dict[str, Any] | None = None,
        status: str = "pending",
    ) -> AgentTask:
        task = AgentTask(
            id=new_id("task"),
            run_id=run_id,
            task_key=task_key,
            title=title,
            agent_name=agent_name,
            stage=stage,
            sequence=sequence,
            status=status,
            dependencies_json=json.dumps(dependencies or []),
            input_json=json.dumps(input_data or {}, ensure_ascii=False, default=str),
            output_json="{}",
        )
        with self.database.session() as session:
            session.add(task)
        return task

    def get_task_by_key(self, run_id: str, task_key: str) -> AgentTask | None:
        with self.database.session() as session:
            return session.scalar(
                select(AgentTask).where(AgentTask.run_id == run_id, AgentTask.task_key == task_key)
            )

    def set_task(
        self,
        task_id: str,
        *,
        status: str | None = None,
        output: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> None:
        with self.database.session() as session:
            task = session.get(AgentTask, task_id)
            if task is None:
                raise KeyError(f"Task not found: {task_id}")
            if status is not None:
                task.status = status
                if status == "running" and task.started_at is None:
                    task.started_at = utcnow()
                if status in {"succeeded", "failed", "cancelled"}:
                    task.completed_at = utcnow()
            if output is not None:
                task.output_json = json.dumps(output, ensure_ascii=False, default=str)
            if error_message is not None:
                task.error_message = error_message

    def create_approval(
        self,
        *,
        run_id: str,
        task_id: str,
        operation_type: str,
        payload: dict[str, Any],
        requested_by: str,
    ) -> Approval:
        approval = Approval(
            id=new_id("approval"),
            run_id=run_id,
            task_id=task_id,
            operation_type=operation_type,
            payload_json=json.dumps(payload, ensure_ascii=False, default=str),
            status="pending",
            requested_by=requested_by,
        )
        with self.database.session() as session:
            session.add(approval)
        return approval

    def decide_approval(
        self,
        approval_id: str,
        *,
        decision: str,
        decided_by: str,
        rejection_reason: str | None,
    ) -> Approval:
        with self.database.session() as session:
            approval = session.get(Approval, approval_id)
            if approval is None:
                raise KeyError(f"Approval not found: {approval_id}")
            if approval.status != "pending":
                return approval
            approval.status = "approved" if decision == "approve" else "rejected"
            approval.decided_by = decided_by
            approval.rejection_reason = rejection_reason
            approval.decided_at = utcnow()
            session.flush()
            return approval

    def get_approval(self, approval_id: str) -> Approval | None:
        with self.database.session() as session:
            return session.get(Approval, approval_id)

    def approvals_for_run(self, run_id: str) -> list[Approval]:
        with self.database.session() as session:
            return list(
                session.scalars(select(Approval).where(Approval.run_id == run_id).order_by(Approval.created_at))
            )

    def run_model(self, run_id: str) -> AgentRun | None:
        with self.database.session() as session:
            return session.scalar(
                select(AgentRun)
                .where(AgentRun.id == run_id)
                .options(
                    selectinload(AgentRun.tasks),
                    selectinload(AgentRun.approvals),
                    selectinload(AgentRun.tool_invocations),
                )
            )

    def serialize_run(self, run_id: str) -> dict[str, Any]:
        run = self.run_model(run_id)
        if run is None:
            raise KeyError(f"Run not found: {run_id}")
        return {
            "id": run.id,
            "conversation_id": run.conversation_id,
            "user_message": run.user_message,
            "request_kind": run.request_kind,
            "risk_level": run.risk_level,
            "status": run.status,
            "current_agent": run.current_agent,
            "final_response": run.final_response,
            "error_message": run.error_message,
            "metadata": parse_json(run.metadata_json, {}),
            "tasks": [
                {
                    "id": task.id,
                    "task_key": task.task_key,
                    "title": task.title,
                    "agent_name": task.agent_name,
                    "stage": task.stage,
                    "status": task.status,
                    "sequence": task.sequence,
                    "dependencies": parse_json(task.dependencies_json, []),
                    "input": parse_json(task.input_json, {}),
                    "output": parse_json(task.output_json, {}),
                    "error_message": task.error_message,
                }
                for task in sorted(run.tasks, key=lambda item: item.sequence)
            ],
            "approvals": [
                {
                    "id": approval.id,
                    "run_id": approval.run_id,
                    "task_id": approval.task_id,
                    "operation_type": approval.operation_type,
                    "payload": parse_json(approval.payload_json, {}),
                    "status": approval.status,
                    "requested_by": approval.requested_by,
                    "decided_by": approval.decided_by,
                    "rejection_reason": approval.rejection_reason,
                }
                for approval in sorted(run.approvals, key=lambda item: item.created_at)
            ],
            "tool_invocations": [
                {
                    "id": invocation.id,
                    "operation_id": invocation.operation_id,
                    "task_id": invocation.task_id,
                    "agent_name": invocation.agent_name,
                    "tool_name": invocation.tool_name,
                    "request": parse_json(invocation.request_json, {}),
                    "response": parse_json(invocation.response_json, {}),
                    "status": invocation.status,
                    "retry_count": invocation.retry_count,
                    "error_message": invocation.error_message,
                }
                for invocation in sorted(run.tool_invocations, key=lambda item: item.started_at)
            ],
        }

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.database.session() as session:
            ids = list(
                session.scalars(select(AgentRun.id).order_by(AgentRun.created_at.desc()).limit(limit))
            )
        return [self.serialize_run(run_id) for run_id in ids]

    def messages_for_conversation(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.database.session() as session:
            messages = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc())
            ).all()
            return [
                {
                    "id": item.id,
                    "role": item.role,
                    "content": item.content,
                    "run_id": item.run_id,
                    "created_at": item.created_at.isoformat(),
                }
                for item in messages
            ]


    def metrics(self) -> dict[str, Any]:
        """Return lightweight operational metrics without an external metrics stack."""

        with self.database.session() as session:
            run_rows = session.execute(
                select(AgentRun.status, func.count(AgentRun.id)).group_by(AgentRun.status)
            ).all()
            task_rows = session.execute(
                select(AgentTask.status, func.count(AgentTask.id)).group_by(AgentTask.status)
            ).all()
            approval_rows = session.execute(
                select(Approval.status, func.count(Approval.id)).group_by(Approval.status)
            ).all()
            tool_rows = session.execute(
                select(ToolInvocation.status, func.count(ToolInvocation.id)).group_by(
                    ToolInvocation.status
                )
            ).all()
            retries = session.scalar(select(func.coalesce(func.sum(ToolInvocation.retry_count), 0)))

        return {
            "runs": {str(status): int(count) for status, count in run_rows},
            "tasks": {str(status): int(count) for status, count in task_rows},
            "approvals": {str(status): int(count) for status, count in approval_rows},
            "tool_invocations": {str(status): int(count) for status, count in tool_rows},
            "total_retries": int(retries or 0),
        }
