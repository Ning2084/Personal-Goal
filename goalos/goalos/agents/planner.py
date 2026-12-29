from __future__ import annotations

from typing import Any

from goalos.life_goals.catalog import get_profile
from goalos.schemas.enums import GoalKind


class PlannerAgent:
    """按五类 Life Goal 生成里程碑与任务（已移除 Agent Harness 通用模板）。"""

    def plan(self, goal: dict[str, Any]) -> dict[str, Any]:
        kind_raw = goal.get("kind") or (goal.get("life_config") or {}).get("kind")
        try:
            kind = GoalKind(kind_raw) if kind_raw else GoalKind.NEWS_BRIEF
            profile = get_profile(kind)
        except ValueError:
            kind = GoalKind.NEWS_BRIEF
            profile = get_profile(kind)

        title = goal.get("title") or profile.title_zh
        criteria = list(goal.get("acceptance_criteria") or profile.acceptance_criteria)
        deliverables = list(goal.get("deliverables") or profile.deliverables)
        tone = profile.tone.value

        planners = {
            GoalKind.NEWS_BRIEF: self._plan_news,
            GoalKind.MEDIA_RECO: self._plan_media,
            GoalKind.NOVEL_RECO: self._plan_novel,
            GoalKind.TRIP_PLAN: self._plan_trip,
            GoalKind.DINING_RECO: self._plan_dining,
        }
        return planners[kind](title, criteria, deliverables, tone, profile)

    def _base_milestones(self, mid_title: str, mid_desc: str, criteria: list[str]) -> list[dict[str, Any]]:
        return [
            {
                "title": "偏好与约束确认",
                "description": "写入本任务专属 Memory，确认必填字段",
                "order_index": 0,
                "acceptance_criteria": ["专属 Memory 已初始化", "必填偏好已确认"],
            },
            {
                "title": mid_title,
                "description": mid_desc,
                "order_index": 1,
                "acceptance_criteria": ["检索结果已落库", "去重完成"],
            },
            {
                "title": "合成与验收",
                "description": "按任务语气生成 Artifact，并对照验收标准核验",
                "order_index": 2,
                "acceptance_criteria": criteria,
            },
        ]

    def _plan_news(self, title, criteria, deliverables, tone, profile):
        milestones = self._base_milestones(
            "增量抓取与主题过滤",
            f"围绕「{title}」拉取官方源并按主题过滤（语气：{tone}）",
            criteria,
        )
        tasks = [
            {
                "title": "初始化新闻 Memory",
                "description": f"命名空间 {profile.memory_namespace}；记录 topics/sources；语气={tone}",
                "milestone_index": 0,
                "priority": 10,
                "required_agent": "goal_manager",
                "required_tools": ["memory.write"],
                "acceptance_criteria": ["memory_namespace 已写入", "topics 已确认"],
                "risk_level": "low",
            },
            {
                "title": "拉取官方新闻增量",
                "description": "调用官方源（新闻联播摘要/新华社等），仅 since 上次成功",
                "milestone_index": 1,
                "priority": 9,
                "required_agent": "researcher",
                "required_tools": ["news.fetch_official", "workspace.write"],
                "acceptance_criteria": ["原始条目已保存", "含来源 URL"],
                "risk_level": "low",
            },
            {
                "title": "按关注主题过滤",
                "description": "金融/粮食安全/房价/AI 等用户主题过滤，排除 seen_article_ids",
                "milestone_index": 1,
                "priority": 8,
                "required_agent": "researcher",
                "required_tools": ["news.filter_by_topic"],
                "acceptance_criteria": ["过滤列表就绪"],
                "risk_level": "low",
            },
            {
                "title": "生成客观周报 Artifact",
                "description": f"DeepSeek 按严谨客观语气合成；交付：{', '.join(map(str, deliverables))}",
                "milestone_index": 2,
                "priority": 7,
                "required_agent": "executor",
                "required_tools": ["artifact.create"],
                "acceptance_criteria": ["周报已登记", "证据已关联"],
                "risk_level": "medium",
            },
            {
                "title": "验收周报",
                "description": "核对主题覆盖、来源完整、无煽动表述",
                "milestone_index": 2,
                "priority": 6,
                "required_agent": "verifier",
                "required_tools": [],
                "acceptance_criteria": ["验证通过"],
                "risk_level": "low",
            },
        ]
        return {"milestones": milestones, "tasks": tasks}

    def _plan_media(self, title, criteria, deliverables, tone, profile):
        milestones = self._base_milestones(
            "双轨检索（热点+小众）",
            f"围绕「{title}」检索大众热点与小众有看点（语气：{tone}）",
            criteria,
        )
        tasks = [
            {
                "title": "初始化影视 Memory",
                "description": f"命名空间 {profile.memory_namespace}；口味/忌雷/seen；语气={tone}",
                "milestone_index": 0,
                "priority": 10,
                "required_agent": "goal_manager",
                "required_tools": ["memory.write"],
                "acceptance_criteria": ["偏好已写入", "cadence 已确认"],
                "risk_level": "low",
            },
            {
                "title": "检索大众热点",
                "description": "按 cadence 窗口拉取热度靠前影片/剧集",
                "milestone_index": 1,
                "priority": 9,
                "required_agent": "researcher",
                "required_tools": ["media.search_hot", "workspace.write"],
                "acceptance_criteria": ["热点候选已保存"],
                "risk_level": "low",
            },
            {
                "title": "检索小众有看点",
                "description": "评分高、热度中低或口碑名单",
                "milestone_index": 1,
                "priority": 8,
                "required_agent": "researcher",
                "required_tools": ["media.search_niche"],
                "acceptance_criteria": ["小众候选已保存"],
                "risk_level": "low",
            },
            {
                "title": "生成人性化影视简报",
                "description": f"体验向文案；交付：{', '.join(map(str, deliverables))}；含相对上期 diff",
                "milestone_index": 2,
                "priority": 7,
                "required_agent": "executor",
                "required_tools": ["artifact.create"],
                "acceptance_criteria": ["双轨均有条目", "已排除 seen"],
                "risk_level": "medium",
            },
            {
                "title": "验收影视简报",
                "description": "核对双轨、排除列表、理由完整",
                "milestone_index": 2,
                "priority": 6,
                "required_agent": "verifier",
                "required_tools": [],
                "acceptance_criteria": ["验证通过"],
                "risk_level": "low",
            },
        ]
        return {"milestones": milestones, "tasks": tasks}

    def _plan_novel(self, title, criteria, deliverables, tone, profile):
        milestones = self._base_milestones(
            "书目增量检索",
            f"围绕「{title}」按题材检索书目（语气：{tone}）",
            criteria,
        )
        tasks = [
            {
                "title": "初始化小说 Memory",
                "description": f"命名空间 {profile.memory_namespace}；题材/已读；语气={tone}",
                "milestone_index": 0,
                "priority": 10,
                "required_agent": "goal_manager",
                "required_tools": ["memory.write"],
                "acceptance_criteria": ["题材偏好已写入"],
                "risk_level": "low",
            },
            {
                "title": "检索书目增量",
                "description": "目录/口碑增量，排除已读",
                "milestone_index": 1,
                "priority": 9,
                "required_agent": "researcher",
                "required_tools": ["novel.search_catalog", "workspace.write"],
                "acceptance_criteria": ["候选书目已保存"],
                "risk_level": "low",
            },
            {
                "title": "生成人性化书单",
                "description": f"交付：{', '.join(map(str, deliverables))}；禁止输出正文",
                "milestone_index": 2,
                "priority": 7,
                "required_agent": "executor",
                "required_tools": ["artifact.create"],
                "acceptance_criteria": ["书单已登记", "无正文盗版"],
                "risk_level": "medium",
            },
            {
                "title": "验收书单",
                "description": "核对已读排除与题材匹配",
                "milestone_index": 2,
                "priority": 6,
                "required_agent": "verifier",
                "required_tools": [],
                "acceptance_criteria": ["验证通过"],
                "risk_level": "low",
            },
        ]
        return {"milestones": milestones, "tasks": tasks}

    def _plan_trip(self, title, criteria, deliverables, tone, profile):
        milestones = [
            {
                "title": "行程约束确认",
                "description": "出发/返程窗、人数、预算写入 trip Memory",
                "order_index": 0,
                "acceptance_criteria": ["必填约束齐全"],
            },
            {
                "title": "方案检索与报价",
                "description": "多交通 + 酒店报价快照 + 攻略提示",
                "order_index": 1,
                "acceptance_criteria": ["≥2 种交通", "报价含时间戳"],
            },
            {
                "title": "行程合成与动态改线",
                "description": "人性化行程书；支持 replan 升版",
                "order_index": 2,
                "acceptance_criteria": criteria,
            },
        ]
        tasks = [
            {
                "title": "初始化旅游 Memory",
                "description": f"命名空间 {profile.memory_namespace}；语气={tone}",
                "milestone_index": 0,
                "priority": 10,
                "required_agent": "goal_manager",
                "required_tools": ["memory.write"],
                "acceptance_criteria": ["出发城市、抵达城市、出发/返程小时、人数已确认"],
                "risk_level": "low",
            },
            {
                "title": "检索交通方案",
                "description": "高铁/飞机/其他可行方式对比",
                "milestone_index": 1,
                "priority": 9,
                "required_agent": "researcher",
                "required_tools": ["trip.transport", "workspace.write"],
                "acceptance_criteria": ["至少两种方案"],
                "risk_level": "low",
            },
            {
                "title": "酒店报价快照",
                "description": "聚合报价（无 Key 时用 fixture）；记录抓取时间",
                "milestone_index": 1,
                "priority": 8,
                "required_agent": "researcher",
                "required_tools": ["trip.hotel_quote"],
                "acceptance_criteria": ["快照已保存"],
                "risk_level": "medium",
            },
            {
                "title": "攻略提示检索",
                "description": "合规攻略/用户粘贴摘要，非未授权爬取",
                "milestone_index": 1,
                "priority": 7,
                "required_agent": "researcher",
                "required_tools": ["trip.ugc_hints"],
                "acceptance_criteria": ["提示已归档"],
                "risk_level": "low",
            },
            {
                "title": "生成人性化行程书",
                "description": f"交付：{', '.join(map(str, deliverables))}；预留 T-7/T-3/T-1 刷新",
                "milestone_index": 2,
                "priority": 6,
                "required_agent": "executor",
                "required_tools": ["artifact.create"],
                "acceptance_criteria": ["行程书 v1 已登记"],
                "risk_level": "medium",
            },
            {
                "title": "验收行程（高风险预订需审批）",
                "description": "核验时间窗；订票类动作走 HITL",
                "milestone_index": 2,
                "priority": 5,
                "required_agent": "verifier",
                "required_tools": [],
                "acceptance_criteria": ["验证通过或进入审批"],
                "risk_level": "high",
            },
        ]
        return {"milestones": milestones, "tasks": tasks}

    def _plan_dining(self, title, criteria, deliverables, tone, profile):
        milestones = self._base_milestones(
            "POI 与通勤检索",
            f"围绕「{title}」按距离/通勤与餐次检索（语气：{tone}）",
            criteria,
        )
        tasks = [
            {
                "title": "初始化餐饮 Memory",
                "description": f"命名空间 {profile.memory_namespace}；忌口/预算；语气={tone}",
                "milestone_index": 0,
                "priority": 10,
                "required_agent": "goal_manager",
                "required_tools": ["memory.write"],
                "acceptance_criteria": ["location/party_size/meal_slot 已确认"],
                "risk_level": "low",
            },
            {
                "title": "检索候选饭馆",
                "description": "半径或通勤约束内 POI + 人均",
                "milestone_index": 1,
                "priority": 9,
                "required_agent": "researcher",
                "required_tools": ["dining.search_poi", "dining.estimate_commute", "workspace.write"],
                "acceptance_criteria": ["候选列表已保存"],
                "risk_level": "low",
            },
            {
                "title": "生成双方案推荐卡",
                "description": (
                    f"性价比 + 味道优先；味道案人均 ≤ 性价比 ×3；"
                    f"交付：{', '.join(map(str, deliverables))}"
                ),
                "milestone_index": 2,
                "priority": 7,
                "required_agent": "executor",
                "required_tools": ["artifact.create"],
                "acceptance_criteria": ["两套方案齐全", "3 倍规则满足"],
                "risk_level": "medium",
            },
            {
                "title": "验收餐饮方案",
                "description": "核对约束与倍率规则",
                "milestone_index": 2,
                "priority": 6,
                "required_agent": "verifier",
                "required_tools": [],
                "acceptance_criteria": ["验证通过"],
                "risk_level": "low",
            },
        ]
        return {"milestones": milestones, "tasks": tasks}
