"""把历史英文任务/里程碑标题映射为中文（展示与落库归一化）。"""

from __future__ import annotations

import re

_EXACT: dict[str, str] = {
    "Foundation & Research": "基础与调研",
    "Study requirements and gather references": "梳理需求并收集参考资料",
    "Implementation": "实现与搭建",
    "Verification & Delivery": "验收与交付",
    "Verify acceptance criteria and package deliverables": "对照验收标准核验并整理交付物",
    "Parse and confirm goal structure": "确认目标信息完整",
    "Validate goal fields and clarifying questions": "核对目标字段与待澄清问题是否齐全",
    "Research Agent Harness references": "调研 Agent Harness 相关资料",
    "Collect docs on sandbox, durable execution, multi-agent": "收集沙箱、持久化执行、多智能体等资料",
    "Implement Agent Loop and Tool Gateway": "搭建 Agent 循环与工具网关",
    "ReAct loop, policy engine, persistence checkpoints": "实现规划-执行循环、权限策略与状态持久化",
    "Validate Sandbox isolation": "验证沙箱隔离执行",
    "Run sandbox command with resource limits and logging": "在受限沙箱中执行命令并记录结果（可能需你审批）",
    "Produce deliverables": "产出交付物",
    "Run Verification Agent": "运行最终验证",
    "Check acceptance criteria, evidence coverage, artifacts": "对照验收标准、证据与交付物做最终核验",
    "Create 8-week execution plan with weekly milestones and 15h budget": "制定 8 周执行计划（含每周里程碑与 15 小时预算）",
    "Normalize task backlog: remove placeholder tasks and define Week 1-8 milestones": "整理事项清单：去掉无效占位，明确第 1–8 周里程碑",
    "Week 1: Project scaffold, repo setup, and baseline observability": "第 1 周：项目脚手架、仓库初始化与基础可观测性",
    "Initialize Python project structure for the Personal Agent, configure dependency management, set up Langfuse tracing skeleton, and define the Sandbox execution interface stub. Establish the 8-week milestone plan with 15h/week budget.": "初始化 Personal Agent 的 Python 项目结构，配置依赖管理，搭建 Langfuse 追踪骨架，定义沙箱执行接口，并落实每周 15 小时的 8 周计划。",
    "Demo User": "演示用户",
}


def zh_text(text: str | None) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    if raw in _EXACT:
        return _EXACT[raw]
    low = raw.lower()
    for k, v in _EXACT.items():
        if k.lower() == low:
            return v
    m = re.match(r"^Build core system for:\s*(.+)$", raw, flags=re.I)
    if m:
        return f"围绕「{m.group(1)}」完成核心能力搭建"
    m = re.match(r"^Generate:\s*(.+)$", raw, flags=re.I)
    if m:
        return f"生成：{m.group(1)}"
    m = re.match(r"^Week\s*(\d+)\s*:\s*(.+)$", raw, flags=re.I)
    if m:
        return f"第 {m.group(1)} 周：{zh_text(m.group(2))}"
    if re.fullmatch(r"new task", raw, flags=re.I):
        return "无效占位事项"
    return raw
