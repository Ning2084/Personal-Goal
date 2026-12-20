from __future__ import annotations

from goalos.governance.casbin_engine import casbin_gate
from goalos.governance.registry import ToolRegistry, ToolSpec
from goalos.schemas.enums import PolicyDecision, RiskLevel
from goalos.schemas.models import AgentAction, PolicyResult


class PolicyEngine:
    """Tool governance: Casbin gate + risk allow / deny / ask (Harness §11 / §23)."""

    CRITICAL_ALWAYS_ASK = {"network.request", "sandbox.exec"}
    DENY_UNLESS_AUTHORIZED = {"network.request"}

    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def _resolve_tool(self, action: AgentAction) -> str | None:
        tool_name = action.tool_name or action.action_type
        if isinstance(tool_name, str) and tool_name.startswith("EXECUTE_"):
            tool_name = "sandbox.exec"
        if action.action_type in ("EXECUTE_SANDBOX", "EXECUTE_SANDBOX".lower()):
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

    def evaluate(
        self,
        action: AgentAction,
        authorization_scope: list[str] | None = None,
        agent_subject: str = "goal_manager",
    ) -> PolicyResult:
        scope = set(authorization_scope or [])
        tool_name = self._resolve_tool(action)

        spec: ToolSpec | None = self.registry.get(str(tool_name)) if tool_name else None

        def _risk(value: RiskLevel | str) -> RiskLevel:
            return value if isinstance(value, RiskLevel) else RiskLevel(value)

        risk = _risk(action.risk_level)
        if spec:
            order = list(RiskLevel)
            risk = order[max(order.index(risk), order.index(_risk(spec.risk_level)))]

        # Casbin hard deny/allow when policy matches
        if tool_name:
            subject = "agent_critical" if ("critical" in scope or "network" in scope) else agent_subject
            decision = casbin_gate.enforce(subject, tool_name, "call", risk.value)
            if decision is False:
                return PolicyResult(
                    decision=PolicyDecision.DENY,
                    risk_level=risk,
                    reason=f"Casbin denied {tool_name} for {subject}",
                )

        if action.requires_approval or risk in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            if tool_name in self.DENY_UNLESS_AUTHORIZED and "network" not in scope and "critical" not in scope:
                return PolicyResult(
                    decision=PolicyDecision.DENY,
                    risk_level=risk,
                    reason=f"Tool {tool_name} denied: not in authorization scope",
                )
            return PolicyResult(
                decision=PolicyDecision.ASK,
                risk_level=risk,
                reason=f"High-risk tool {tool_name} requires human approval",
                requires_approval=True,
            )

        if risk == RiskLevel.MEDIUM and "write_workspace" not in scope and tool_name and "write" in str(tool_name):
            return PolicyResult(
                decision=PolicyDecision.ASK,
                risk_level=risk,
                reason="Write operations require approval under current scope",
                requires_approval=True,
            )

        if spec is None and tool_name and str(tool_name) not in {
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
        }:
            return PolicyResult(
                decision=PolicyDecision.DENY,
                risk_level=RiskLevel.HIGH,
                reason=f"Unknown tool: {tool_name}",
            )

        return PolicyResult(
            decision=PolicyDecision.ALLOW,
            risk_level=risk,
            reason="Policy allow (Casbin+risk)",
        )
