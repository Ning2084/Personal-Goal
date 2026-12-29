from goalos.governance.casbin_engine import casbin_gate
from goalos.governance.policy import PolicyEngine
from goalos.governance.registry import default_registry
from goalos.schemas.enums import PolicyDecision, RiskLevel
from goalos.schemas.models import AgentAction


def test_casbin_ask_for_sandbox():
    assert casbin_gate.decision("goal_manager", "sandbox.exec", "call") == "ask"
    engine = PolicyEngine(default_registry())
    action = AgentAction(
        action_type="EXECUTE_SANDBOX",
        reason="run",
        tool_name="sandbox.exec",
        risk_level=RiskLevel.HIGH,
    )
    result = engine.evaluate(action, ["read"])
    assert result.decision == PolicyDecision.ASK


def test_casbin_deny_network():
    assert casbin_gate.decision("goal_manager", "network.request", "call") == "deny"
