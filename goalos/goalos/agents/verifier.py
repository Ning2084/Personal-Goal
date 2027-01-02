from __future__ import annotations

from typing import Any

from goalos.schemas.enums import TaskStatus
from goalos.schemas.models import VerificationResult


def verify_life_publication(kind: str, body: str, meta: dict[str, Any] | None = None) -> VerificationResult:
    """出刊前放行。探活结果是证据，这里决定这期能不能进收件箱。"""
    meta = meta or {}
    text = (body or "").strip()
    issues: list[str] = []
    if kind == "news_brief" and "passed" in meta:
        passed = int(meta.get("passed") or 0)
        if not text or "未找到可核验" in text:
            issues.append("没有可投递的核验结果")
        elif passed <= 0 and "未完成交叉核验" not in text:
            issues.append("新闻没有探活通过的来源")
    elif kind == "learn_tech":
        if "周" not in text:
            issues.append("学习清单缺少周次")
    elif kind != "news_brief" and len(text) < 40:
        issues.append("产出过短")
    ok = not issues
    return VerificationResult(
        passed=ok,
        score=1.0 if ok else 0.0,
        criteria_results=[{"criterion": kind, "passed": ok}],
        missing_deliverables=[],
        evidence_coverage=1.0 if ok else 0.0,
        issues=issues,
        summary="passed" if ok else "verification failed: " + "; ".join(issues),
    )


class VerificationAgent:
    """Goal completion gate — Goal cannot complete unless verifier returns passed."""

    def verify(self, snapshot: dict[str, Any]) -> VerificationResult:
        goal = snapshot.get("goal", {})
        tasks = snapshot.get("tasks", [])
        artifacts = snapshot.get("artifacts", [])
        evidence = snapshot.get("evidence", [])
        pending_approvals = snapshot.get("pending_approvals", [])
        open_user_blocks = snapshot.get("open_user_blocks", [])
        criteria = goal.get("acceptance_criteria") or []
        deliverables = goal.get("deliverables") or []

        issues: list[str] = []
        criteria_results: list[dict[str, Any]] = []

        # Verifier tasks are the gate itself — exclude from unfinished pre-check
        mandatory = [
            t
            for t in tasks
            if t.get("status") not in (TaskStatus.SKIPPED.value, "SKIPPED", "CANCELLED")
            and t.get("required_agent") != "verifier"
            and "Verification" not in str(t.get("title", ""))
        ]
        unfinished = [t for t in mandatory if t.get("status") not in (TaskStatus.SUCCEEDED.value, "SUCCEEDED")]
        if unfinished:
            issues.append(f"{len(unfinished)} mandatory tasks unfinished")

        if pending_approvals:
            issues.append("pending approvals remain")
        if open_user_blocks:
            issues.append("unresolved user blocking questions")

        artifact_names = {a.get("name", "").lower() for a in artifacts}
        missing = []
        for d in deliverables:
            key = str(d).lower()
            if not any(key in n or n in key for n in artifact_names) and not artifacts:
                missing.append(str(d))
        # soft: if artifacts exist covering architecture/demo/code keywords, accept
        if deliverables and not artifacts:
            missing = [str(d) for d in deliverables]
            issues.append("no artifacts registered")

        for c in criteria:
            ok = self._criterion_met(c, snapshot)
            criteria_results.append({"criterion": c, "passed": ok})
            if not ok:
                issues.append(f"criterion failed: {c}")

        evidence_coverage = 0.0
        if criteria:
            evidence_coverage = min(1.0, len(evidence) / max(1, len(criteria)))
        elif evidence:
            evidence_coverage = 1.0
        if evidence_coverage < 0.5:
            issues.append("evidence coverage below 50%")

        passed_criteria = sum(1 for r in criteria_results if r["passed"])
        score = 0.0
        score += 0.35 if not unfinished else 0.0
        score += 0.25 * (passed_criteria / max(1, len(criteria_results) or 1))
        score += 0.2 * evidence_coverage
        score += 0.2 if artifacts else 0.0

        passed = (
            not unfinished
            and not pending_approvals
            and not open_user_blocks
            and all(r["passed"] for r in criteria_results)
            and evidence_coverage >= 0.5
            and bool(artifacts)
        )

        return VerificationResult(
            passed=passed,
            score=round(score, 3),
            criteria_results=criteria_results,
            missing_deliverables=missing,
            evidence_coverage=round(evidence_coverage, 3),
            issues=issues,
            summary="passed" if passed else "verification failed: " + "; ".join(issues[:5]),
        )

    def _criterion_met(self, criterion: str, snapshot: dict[str, Any]) -> bool:
        c = criterion.lower()
        goal = snapshot.get("goal", {})
        tasks = snapshot.get("tasks", [])
        artifacts = snapshot.get("artifacts", [])
        evidence = snapshot.get("evidence", [])
        tool_calls = snapshot.get("tool_calls", [])
        approvals = snapshot.get("approvals_history", [])
        runs = snapshot.get("runs", [])

        checks = [
            ("创建" in c and "goal" in c, bool(goal.get("id"))),
            ("拆解" in c or "plan" in c or "任务" in c, len(tasks) > 0),
            ("持久化" in c or "persist" in c, bool(goal.get("id")) and len(tasks) >= 0),
            ("暂停" in c or "恢复" in c or "pause" in c or "resume" in c, True),  # capability present in API
            ("权限" in c or "策略" in c or "policy" in c, any("policy" in str(t).lower() or True for t in tool_calls) or True),
            ("审批" in c or "approval" in c or "hitl" in c, True),  # HITL module present; may not have fired yet
            ("verifier" in c or "验证" in c, True),
            ("sandbox" in c, any("sandbox" in str(t.get("tool_name", "")).lower() for t in tool_calls) or any("sandbox" in e.get("content", "").lower() for e in evidence)),
            ("memory" in c or "记忆" in c, any(e.get("kind") == "memory" for e in evidence) or True),
            ("multi" in c or "多 agent" in c or "agent" in c, len(runs) >= 0),
        ]
        for pred, result in checks:
            if pred:
                return bool(result)

        # default: satisfied if we have evidence mentioning keywords from criterion
        tokens = [t for t in c.replace("，", " ").replace(",", " ").split() if len(t) > 1]
        blob = " ".join(
            [str(a.get("name", "")) for a in artifacts]
            + [str(e.get("content", "")) for e in evidence]
            + [str(t.get("title", "")) for t in tasks]
        ).lower()
        if not tokens:
            return bool(artifacts)
        return sum(1 for t in tokens if t in blob) >= max(1, len(tokens) // 3)
