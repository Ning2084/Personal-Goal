from goalos.governance.policy import PolicyEngine
from goalos.governance.registry import default_registry
from goalos.schemas.enums import PolicyDecision, RiskLevel
from goalos.schemas.models import AgentAction


def test_low_risk_allowed():
    engine = PolicyEngine(default_registry())
    action = AgentAction(action_type="SEARCH", reason="q", tool_name="search.web", risk_level=RiskLevel.LOW)
    result = engine.evaluate(action, ["read"])
    assert result.decision == PolicyDecision.ALLOW


def test_sandbox_requires_approval():
    engine = PolicyEngine(default_registry())
    action = AgentAction(
        action_type="EXECUTE_SANDBOX",
        reason="run",
        tool_name="sandbox.exec",
        risk_level=RiskLevel.HIGH,
        requires_approval=True,
    )
    result = engine.evaluate(action, ["read", "write_workspace", "sandbox_low"])
    assert result.decision == PolicyDecision.ASK


def test_network_denied_without_scope():
    engine = PolicyEngine(default_registry())
    action = AgentAction(
        action_type="tool_call",
        reason="exfil",
        tool_name="network.request",
        risk_level=RiskLevel.CRITICAL,
        requires_approval=True,
    )
    result = engine.evaluate(action, ["read"])
    assert result.decision == PolicyDecision.DENY
