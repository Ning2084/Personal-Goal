from goalos.agents.verifier import VerificationAgent


def test_verifier_rejects_incomplete():
    v = VerificationAgent()
    result = v.verify(
        {
            "goal": {"id": "g1", "acceptance_criteria": ["可以创建一个长期 Goal"], "deliverables": ["架构文档"]},
            "tasks": [{"id": "t1", "status": "READY", "title": "todo"}],
            "artifacts": [],
            "evidence": [],
            "pending_approvals": [],
            "open_user_blocks": [],
            "tool_calls": [],
            "runs": [],
            "approvals_history": [],
        }
    )
    assert result.passed is False


def test_verifier_passes_complete():
    v = VerificationAgent()
    result = v.verify(
        {
            "goal": {
                "id": "g1",
                "acceptance_criteria": ["可以创建一个长期 Goal", "最终结果可以通过 Verifier 验证"],
                "deliverables": ["架构文档"],
            },
            "tasks": [{"id": "t1", "status": "SUCCEEDED", "title": "done"}],
            "artifacts": [{"name": "架构文档.md", "path": "artifacts/a.md"}],
            "evidence": [
                {"kind": "research", "content": "notes"},
                {"kind": "artifact", "content": "created"},
            ],
            "pending_approvals": [],
            "open_user_blocks": [],
            "tool_calls": [{"tool_name": "sandbox.exec"}],
            "runs": [{"id": "r1"}],
            "approvals_history": [{"status": "APPROVED"}],
        }
    )
    assert result.passed is True
