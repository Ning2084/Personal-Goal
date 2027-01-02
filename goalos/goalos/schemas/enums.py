from __future__ import annotations

from enum import Enum


class GoalKind(str, Enum):
    """当前默认唯一支持的五类 Life Goal；其他类型默认不支持。"""

    NEWS_BRIEF = "news_brief"
    MEDIA_RECO = "media_reco"
    NOVEL_RECO = "novel_reco"
    TRIP_PLAN = "trip_plan"
    DINING_RECO = "dining_reco"
    LEARN_TECH = "learn_tech"


class ToneStyle(str, Enum):
    """任务专属表达偏向：写入该 Goal 的 Memory / 合成提示。"""

    RIGOROUS = "rigorous"  # 新闻等：严谨客观
    HUMANIZED = "humanized"  # 旅游/推荐等：人性化体验表达


class GoalStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    WAITING_USER = "WAITING_USER"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    BLOCKED = "BLOCKED"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    WAITING_USER = "WAITING_USER"
    RETRYING = "RETRYING"
    BLOCKED = "BLOCKED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    SKIPPED = "SKIPPED"


class RunStatus(str, Enum):
    WAITING_USER = "WAITING_USER"
    PAUSED = "PAUSED"
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PolicyDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EDITED_AND_APPROVED = "EDITED_AND_APPROVED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    REVOKED = "REVOKED"


class MemoryLayer(str, Enum):
    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"


class ActionType(str, Enum):
    READ_CONTEXT = "READ_CONTEXT"
    READ_WORKSPACE = "READ_WORKSPACE"
    SEARCH = "SEARCH"
    DELEGATE_AGENT = "DELEGATE_AGENT"
    CREATE_TASK = "CREATE_TASK"
    UPDATE_TASK = "UPDATE_TASK"
    EXECUTE_SANDBOX = "EXECUTE_SANDBOX"
    WRITE_WORKSPACE = "WRITE_WORKSPACE"
    CREATE_ARTIFACT = "CREATE_ARTIFACT"
    REQUEST_USER_INPUT = "REQUEST_USER_INPUT"
    REQUEST_APPROVAL = "REQUEST_APPROVAL"
    RUN_VERIFIER = "RUN_VERIFIER"
    REPLAN = "REPLAN"
    PAUSE_GOAL = "PAUSE_GOAL"
    COMPLETE_GOAL = "COMPLETE_GOAL"
    TOOL_CALL = "tool_call"


class ArtifactStatus(str, Enum):
    DRAFT = "DRAFT"
    READY = "READY"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
