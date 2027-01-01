from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .enums import (
    ActionType,
    ApprovalStatus,
    ArtifactStatus,
    GoalKind,
    GoalStatus,
    MemoryLayer,
    PolicyDecision,
    RiskLevel,
    RunStatus,
    TaskStatus,
    ToneStyle,
)


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class GoalCreate(BaseModel):
    kind: GoalKind
    title: str | None = None
    description: str
    deadline: str | None = None
    weekly_hours: float | None = None
    current_level: dict[str, Any] = Field(default_factory=dict)
    life_config: dict[str, Any] = Field(default_factory=dict)
    deliverables: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    background: str | None = None
    resources: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.MEDIUM
    authorization_scope: list[str] = Field(default_factory=lambda: ["read", "write_workspace", "sandbox_low"])


class GoalUpdate(BaseModel):
    """任务编辑载荷；status / created_at 不在此修改（由 start/pause 等状态机接口变更）。"""

    title: str | None = None
    description: str | None = None
    deadline: str | None = None
    constraints: list[str] | None = None
    acceptance_criteria: list[str] | None = None
    life_config: dict[str, Any] | None = None


class GoalOut(BaseModel):
    id: str
    kind: GoalKind
    title: str
    description: str
    status: GoalStatus
    deadline: str | None = None
    weekly_hours: float | None = None
    current_level: dict[str, Any] = Field(default_factory=dict)
    life_config: dict[str, Any] = Field(default_factory=dict)
    deliverables: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    background: str | None = None
    progress: float = 0.0
    workspace_id: str
    created_at: datetime
    updated_at: datetime
    completed_evidence: list[str] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    token_budget: int = 50_000
    tokens_used: int = 0
    tone: ToneStyle | None = None
    memory_namespace: str | None = None

    model_config = {"from_attributes": True}


class MilestoneOut(BaseModel):
    id: str
    goal_id: str
    title: str
    description: str | None = None
    order_index: int = 0
    status: TaskStatus = TaskStatus.PENDING
    acceptance_criteria: list[str] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    milestone_id: str | None = None
    priority: int = 0
    required_agent: str | None = None
    required_tools: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    depends_on: list[str] = Field(default_factory=list)
    estimated_minutes: int | None = None


class ChatAnswer(BaseModel):
    question: str = Field(default="", max_length=200)
    value: str = Field(default="", max_length=500)


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    confirm: str | None = Field(default=None, max_length=500)
    confirm_question: str | None = Field(default=None, max_length=200)
    marker: Literal["goal", "plan"] | None = None
    answers: list[ChatAnswer] | None = None


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=40)


class ChatMessageOut(BaseModel):
    id: str
    goal_id: str
    role: str
    content: str
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class GoalRefineRequest(BaseModel):
    """大任务下的细化调整：自然语言指令，可落子任务。"""

    instruction: str = Field(min_length=1, max_length=4000)
    create_subtask: bool = True
    update_description: bool = False


class ActivateLifeGoalRequest(BaseModel):
    kind: GoalKind
    description: str | None = None
    title: str | None = None
    auto_start: bool = False


class TaskOut(BaseModel):
    id: str
    goal_id: str
    milestone_id: str | None = None
    title: str
    description: str | None = None
    status: TaskStatus
    priority: int = 0
    required_agent: str | None = None
    required_tools: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    depends_on: list[str] = Field(default_factory=list)
    result_summary: str | None = None
    retry_count: int = 0

    model_config = {"from_attributes": True}


class GoalRefineOut(BaseModel):
    goal: GoalOut
    reply: str
    subtask: TaskOut | None = None
    applied: dict[str, Any] = Field(default_factory=dict)


class LifeResultOut(BaseModel):
    id: str
    user_id: str
    goal_id: str
    kind: str
    title: str
    summary: str
    body: str = ""
    read_at: datetime | None = None
    created_at: datetime
    is_read: bool = False
    goal_title: str | None = None

    model_config = {"from_attributes": True}


class InboxBatchDelete(BaseModel):
    ids: list[str] = Field(default_factory=list)


class RunOut(BaseModel):
    id: str
    goal_id: str
    task_id: str | None = None
    status: RunStatus
    agent_name: str
    steps: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ApprovalDecision(BaseModel):
    decision: ApprovalStatus
    modified_arguments: dict[str, Any] | None = None
    comment: str | None = None


class ApprovalOut(BaseModel):
    id: str
    goal_id: str
    task_id: str | None = None
    run_id: str | None = None
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    risk_level: RiskLevel
    reason: str
    status: ApprovalStatus
    expires_at: datetime | None = None
    created_at: datetime
    decided_at: datetime | None = None
    comment: str | None = None
    # 面向用户的补充说明（列表接口填充）
    goal_title: str | None = None
    goal_kind: str | None = None
    task_title: str | None = None
    risk_summary: str | None = None
    action_summary: str | None = None

    model_config = {"from_attributes": True}


class MemoryCreate(BaseModel):
    layer: MemoryLayer
    content: str
    source: str | None = None
    importance: float = 0.5
    metadata: dict[str, Any] = Field(default_factory=dict)
    task_id: str | None = None
    namespace: str | None = None


class MemoryOut(BaseModel):
    id: str
    goal_id: str
    task_id: str | None = None
    namespace: str | None = None
    layer: MemoryLayer
    content: str
    source: str | None = None
    importance: float = 0.5
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = {"from_attributes": True}


class ArtifactOut(BaseModel):
    id: str
    goal_id: str
    name: str
    path: str
    version: int = 1
    status: ArtifactStatus = ArtifactStatus.DRAFT
    source: str | None = None
    verified: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class EvidenceOut(BaseModel):
    id: str
    goal_id: str
    task_id: str | None = None
    artifact_id: str | None = None
    kind: str
    content: str
    source_url: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AgentAction(BaseModel):
    tool_call_id: str | None = None
    action_type: ActionType | str
    reason: str
    task_id: str | None = None
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    expected_outcome: str | None = None
    risk_level: RiskLevel = RiskLevel.LOW
    requires_approval: bool = False
    success_criteria: list[str] = Field(default_factory=list)
    agent_name: str | None = None
    # builtin：启动/生成等内置流程；chat：会话中发起，仍需人工审批
    approval_source: str = "builtin"


class PolicyResult(BaseModel):
    decision: PolicyDecision
    risk_level: RiskLevel
    reason: str
    requires_approval: bool = False


class VerificationResult(BaseModel):
    passed: bool
    score: float
    criteria_results: list[dict[str, Any]] = Field(default_factory=list)
    missing_deliverables: list[str] = Field(default_factory=list)
    evidence_coverage: float = 0.0
    issues: list[str] = Field(default_factory=list)
    summary: str = ""


class EventOut(BaseModel):
    id: str
    goal_id: str
    kind: str
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = {"from_attributes": True}


class GoalParsed(BaseModel):
    tool_name: str = ""
    tool_call_id: str = ""
    preferences: dict[str, Any] = Field(default_factory=dict)
    facts: dict[str, Any] = Field(default_factory=dict)
    items: list[Any] = Field(default_factory=list)
    title: str
    description: str
    deadline: str | None = None
    weekly_hours: float | None = None
    current_level: dict[str, Any] = Field(default_factory=dict)
    deliverables: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    background: str | None = None
    clarifying_questions: list[str] = Field(default_factory=list)
