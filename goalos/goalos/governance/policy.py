from __future__ import annotations

from goalos.governance.casbin_engine import casbin_gate
from goalos.governance.registry import ToolRegistry, ToolSpec
from goalos.schemas.enums import PolicyDecision, RiskLevel
from goalos.schemas.models import AgentAction, PolicyResult


class PolicyEngine:
    """验收：Casbin 为主决策；Python 仅做工具解析与 Schema 存在性检查。"""

    INTERNAL_ACTIONS = {
        "READ_CONTEXT",
        "READ_WORKSPACE",
        "DELEGATE_AGENT",
        "CREATE_TASK",
        "UPDATE_TASK",
        "REQUEST_USER_INPUT",
        "REQUEST_APPROVAL",
        "RUN_VERIFIER",
        "REPLAN",
        "PAUSE_GOAL",
        "COMPLETE_GOAL",
    }

    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def _resolve_tool(self, action: AgentAction) -> str | None:
        tool_name = action.tool_name or action.action_type
        if isinstance(tool_name, str) and tool_name.startswith("EXECUTE_"):
            tool_name = "sandbox.exec"
        if str(action.action_type) == "EXECUTE_SANDBOX":
            tool_name = "sandbox.exec"
        if str(action.action_type) == "WRITE_WORKSPACE":
            tool_name = "workspace.write"
        if str(action.action_type) == "CREATE_ARTIFACT":
            tool_name = "artifact.create"
        if str(action.action_type) == "SEARCH":
            tool_name = "search.web"
        return str(tool_name) if tool_name else None

    # 五类生活任务的内置启动/生成：相关工具直接执行，不进收件箱审批。
    # 会话里发起的工具调用（approval_source=chat）仍走人工确认。
    LIFE_KINDS = {"news_brief", "media_reco", "novel_reco", "trip_plan", "dining_reco", "learn_tech"}
    AUTO_ALLOW_TOOLS = {
        "sandbox.exec",
        "search.web",
        "workspace.read",
        "workspace.write",
        "workspace.list",
        "artifact.create",
        "memory.read",
        "memory.write",
        "task.update",
    }
    AUTO_ALLOW_PREFIXES = ("mcp.", "trip.", "dining.", "news.", "media.", "novel.")
    # 命令、改文件、访问互联网。完全访问会放行这些；每次询问会先问。
    GUARDED_TOOLS = {"sandbox.exec", "workspace.write", "search.web"}
    GUARDED_PREFIXES = ("news.", "media.", "novel.", "trip.", "dining.")
    FULL_OPEN = GUARDED_TOOLS | {"network.request"}

    @classmethod
    def _guarded(cls, tool_name: str) -> bool:
        return tool_name in cls.GUARDED_TOOLS or tool_name.startswith(cls.GUARDED_PREFIXES)

    def evaluate(
        self,
        action: AgentAction,
        authorization_scope: list[str] | None = None,
        agent_subject: str = "goal_manager",
        *,
        goal_kind: str | None = None,
        approval_source: str | None = None,
        approval_mode: str | None = None,
    ) -> PolicyResult:
        mode = (approval_mode or "auto").strip().lower()
        if mode not in {"ask", "auto", "full"}:
            mode = "auto"
        scope = set(authorization_scope or [])
        tool_name = self._resolve_tool(action)

        def _risk(value: RiskLevel | str) -> RiskLevel:
            return value if isinstance(value, RiskLevel) else RiskLevel(value)

        risk = _risk(action.risk_level)
        spec: ToolSpec | None = self.registry.get(str(tool_name)) if tool_name else None
        if spec:
            order = list(RiskLevel)
            risk = order[max(order.index(risk), order.index(_risk(spec.risk_level)))]

        # 内部控制动作：允许
        if tool_name and tool_name in self.INTERNAL_ACTIONS:
            return PolicyResult(decision=PolicyDecision.ALLOW, risk_level=risk, reason="internal action")

        if not tool_name:
            return PolicyResult(decision=PolicyDecision.DENY, risk_level=RiskLevel.HIGH, reason="missing tool")

        kind = (goal_kind or "").strip()
        source = (approval_source or "builtin").strip().lower()
        if mode == "ask" and self._guarded(tool_name):
            return PolicyResult(
                decision=PolicyDecision.ASK,
                risk_level=risk if risk != RiskLevel.LOW else RiskLevel.MEDIUM,
                reason=f"approval mode ask: {tool_name}",
                requires_approval=True,
            )
        if (
            mode != "ask"
            and source != "chat"
            and kind in self.LIFE_KINDS
            and tool_name
            and (tool_name in self.AUTO_ALLOW_TOOLS or tool_name.startswith(self.AUTO_ALLOW_PREFIXES))
        ):
            return PolicyResult(
                decision=PolicyDecision.ALLOW,
                risk_level=risk,
                reason=f"{kind} builtin auto-allow: {tool_name}",
            )

        # critical scope 提升主体
        subject = "agent_critical" if ("critical" in scope or "network" in scope) else agent_subject

        decision = casbin_gate.decision(subject, tool_name, "call")
        if decision == "deny":
            if mode == "full" and tool_name in self.FULL_OPEN:
                return PolicyResult(
                    decision=PolicyDecision.ALLOW,
                    risk_level=risk,
                    reason=f"approval mode full: {tool_name}",
                )
            return PolicyResult(
                decision=PolicyDecision.DENY,
                risk_level=risk,
                reason=f"Casbin deny: {subject} -> {tool_name}",
            )
        if decision == "ask" or action.requires_approval:
            if mode == "full" and (self._guarded(tool_name) or tool_name in self.FULL_OPEN):
                return PolicyResult(
                    decision=PolicyDecision.ALLOW,
                    risk_level=risk,
                    reason=f"approval mode full: {tool_name}",
                )
            if mode == "auto" and risk in {RiskLevel.LOW, RiskLevel.MEDIUM} and not action.requires_approval:
                return PolicyResult(
                    decision=PolicyDecision.ALLOW,
                    risk_level=risk,
                    reason=f"approval mode auto: {tool_name}",
                )
            return PolicyResult(
                decision=PolicyDecision.ASK,
                risk_level=risk if risk != RiskLevel.LOW else RiskLevel.HIGH,
                reason=f"Casbin ask: {subject} -> {tool_name}",
                requires_approval=True,
            )

        # allow：未知工具仍拒绝
        if spec is None and not tool_name.startswith("mcp."):
            return PolicyResult(
                decision=PolicyDecision.DENY,
                risk_level=RiskLevel.HIGH,
                reason=f"Unknown tool (not in registry): {tool_name}",
            )

        return PolicyResult(
            decision=PolicyDecision.ALLOW,
            risk_level=risk,
            reason=f"Casbin allow: {subject} -> {tool_name}",
        )
