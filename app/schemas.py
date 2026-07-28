from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    confirmation_number: str | None = Field(default=None, max_length=20)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    decided_by: str = Field(default="demo-user", min_length=1, max_length=120)
    rejection_reason: str | None = Field(default=None, max_length=1000)


class AgentDefinitionOut(BaseModel):
    name: str
    role: str
    access: str
    collaboration_mode: str
    tools: list[str]


class TaskOut(BaseModel):
    id: str
    task_key: str
    title: str
    agent_name: str
    stage: str
    status: str
    sequence: int
    dependencies: list[str]
    input: dict[str, Any]
    output: dict[str, Any]
    error_message: str | None


class ApprovalOut(BaseModel):
    id: str
    run_id: str
    task_id: str
    operation_type: str
    payload: dict[str, Any]
    status: str
    requested_by: str
    decided_by: str | None
    rejection_reason: str | None


class ToolInvocationOut(BaseModel):
    id: str
    operation_id: str
    task_id: str
    agent_name: str
    tool_name: str
    request: dict[str, Any]
    response: dict[str, Any]
    status: str
    retry_count: int
    error_message: str | None


class RunOut(BaseModel):
    id: str
    conversation_id: str
    user_message: str
    request_kind: str
    risk_level: str
    status: str
    current_agent: str | None
    final_response: str | None
    error_message: str | None
    metadata: dict[str, Any]
    tasks: list[TaskOut]
    approvals: list[ApprovalOut]
    tool_invocations: list[ToolInvocationOut]


class ChatResponse(BaseModel):
    conversation_id: str
    response: str
    run: RunOut


class HealthResponse(BaseModel):
    status: str
    agent_mode: str
    openai_collaboration_ready: bool
    domain_backend: str
    database: str
    domain: str


class SupervisorAdvice(BaseModel):
    """Optional structured result returned by the OpenAI supervisor."""

    summary: str
    recommended_actions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    review_notes: list[str] = Field(default_factory=list)
