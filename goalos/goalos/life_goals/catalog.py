"""五类默认 Life Goal：独立 Memory 命名空间、语气偏向、周期与字段契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from goalos.schemas.enums import GoalKind, ToneStyle


@dataclass(frozen=True)
class GoalKindProfile:
    kind: GoalKind
    title_zh: str
    summary_zh: str
    tone: ToneStyle
    tone_prompt: str
    """写入合成/报告时的系统语气约束。"""
    memory_namespace: str
    """该 Goal 专属 Memory 命名空间（与其他任务隔离）。"""
    default_cadence: str
    """默认周期：weekly | biweekly | monthly | bimonthly | quarterly | event | on_demand"""
    cadence_options: tuple[str, ...]
    required_fields: tuple[str, ...]
    optional_fields: tuple[str, ...]
    memory_keys: tuple[str, ...]
    """语义记忆中应持久化的偏好键。"""
    deliverables: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    mcp_tools: tuple[str, ...]
    sample_description: str


GOAL_KINDS: dict[GoalKind, GoalKindProfile] = {
    GoalKind.NEWS_BRIEF: GoalKindProfile(
        kind=GoalKind.NEWS_BRIEF,
        title_zh="新闻报道",
        summary_zh="按关注主题订阅新闻增量报道，严谨客观汇总并投递收件箱。",
        tone=ToneStyle.RIGOROUS,
        tone_prompt=(
            "语气必须严谨、客观、可核验；区分事实与评论；禁止夸张与情绪化；"
            "每条结论附来源；不确定处明确标注「未证实」。"
        ),
        memory_namespace="life.news_brief",
        default_cadence="weekly",
        cadence_options=("weekly", "biweekly", "monthly"),
        required_fields=("topics", "cadence"),
        optional_fields=("region", "language", "exclude_keywords"),
        memory_keys=(
            "topics",
            "cadence",
            "region",
            "language",
            "exclude_keywords",
            "seen_article_ids",
            "feedback_tags",
        ),
        deliverables=("主题报道 Markdown", "来源证据列表"),
        acceptance_criteria=(
            "仅覆盖用户勾选主题",
            "每条含标题与可访问来源",
            "无上期已收录重复稿（增量）",
            "文风客观无煽动",
        ),
        mcp_tools=("news.fetch_official", "news.filter_by_topic"),
        sample_description=(
            "订阅新闻报道。关注：粮食安全、房价、AI/具身智能、股市。"
            "地域默认中国；语言默认中文。要求客观严谨，可溯源。"
        ),
    ),
    GoalKind.MEDIA_RECO: GoalKindProfile(
        kind=GoalKind.MEDIA_RECO,
        title_zh="影视推荐",
        summary_zh="默认每两月推荐大众热点 + 小众有看点影片/剧集，可调周期。",
        tone=ToneStyle.HUMANIZED,
        tone_prompt=(
            "语气亲和、有品味但不夸张；用「适合什么心情/场景」描述体验；"
            "热点与小众分轨说明；避免剧透核心转折。"
        ),
        memory_namespace="life.media_reco",
        default_cadence="bimonthly",
        cadence_options=("weekly", "monthly", "bimonthly", "quarterly"),
        required_fields=("cadence",),
        optional_fields=(
            "reco_count",
            "media_types",
            "genres",
            "avoid_genres",
            "seen_titles",
        ),
        memory_keys=("genres", "avoid_genres", "seen_ids", "feedback_tags", "cadence", "reco_count"),
        deliverables=("本期影视简报", "相对上期新增 diff"),
        acceptance_criteria=(
            "含大众热点轨与小众有看点轨",
            "排除已看/已标不感兴趣",
            "给出推荐理由（体验向）",
        ),
        mcp_tools=("media.search_hot", "media.search_niche"),
        sample_description=(
            "每两个月推荐电影与电视剧：一条大众热点，一条小众但有看点。"
            "排除恐怖片；喜欢悬疑与科幻。周期可改为每月。"
        ),
    ),
    GoalKind.NOVEL_RECO: GoalKindProfile(
        kind=GoalKind.NOVEL_RECO,
        title_zh="小说推荐",
        summary_zh="默认每季度推荐书目；可改为每月/半年以控制检索开销。",
        tone=ToneStyle.HUMANIZED,
        tone_prompt=(
            "语气像懂阅读习惯的朋友：谈节奏、情绪价值与适合人群；"
            "不剧透结局；只给书目与正版信息，不输出正文。"
        ),
        memory_namespace="life.novel_reco",
        default_cadence="quarterly",
        cadence_options=("monthly", "quarterly", "semiannual"),
        required_fields=("cadence",),
        optional_fields=("reco_count", "genres", "length_pref", "seen_titles", "language"),
        memory_keys=("genres", "length_pref", "seen_ids", "feedback_tags", "cadence", "reco_count"),
        deliverables=("本期书单", "推荐理由卡"),
        acceptance_criteria=("排除已读", "含题材匹配理由", "无正文盗版内容"),
        mcp_tools=("novel.search_catalog",),
        sample_description=(
            "每三个月推荐小说。偏好：科幻、推理；不喜欢无脑爽文。"
            "篇幅中长篇；只要书目与理由，不要正文。"
        ),
    ),
    GoalKind.TRIP_PLAN: GoalKindProfile(
        kind=GoalKind.TRIP_PLAN,
        title_zh="旅游规划",
        summary_zh="按出发/返程约束生成多交通方案与行程，支持动态改线与报价刷新。",
        tone=ToneStyle.HUMANIZED,
        tone_prompt=(
            "语气人性化、像靠谱旅伴：写清节奏松紧、步行强度、吃饭空隙；"
            "价格与时刻用客观数字；主观体验用「适合/不太适合」表述并说明原因。"
        ),
        memory_namespace="life.trip_plan",
        default_cadence="event",
        cadence_options=("event",),
        required_fields=("origin", "destination", "depart_at", "return_at", "party_size", "budget_cny", "follow_reminders"),
        optional_fields=(
            "transport_prefs",
            "hotel_prefs",
            "pace",
            "interests",
        ),
        memory_keys=(
            "origin_home",
            "budget_cny",
            "interests",
            "hotel_prefs",
            "party_defaults",
            "past_trips",
        ),
        deliverables=("行程书多版本", "交通对比", "酒店报价快照"),
        acceptance_criteria=(
            "满足出发/返程时间窗、人数与总预算",
            "至少两种出行方式",
            "报价带时间戳",
            "改期可生成新版本 Artifact",
        ),
        mcp_tools=("trip.transport", "trip.hotel_quote", "trip.ugc_hints"),
        sample_description=(
            "2026年1月1日 08:00 两名成人从北京出发，抵达大连游玩三天，"
            "1月4日 18:00 返程。需要多种出行方式、酒店比价与可动态更新的路线。"
        ),
    ),
    GoalKind.DINING_RECO: GoalKindProfile(
        kind=GoalKind.DINING_RECO,
        title_zh="饭馆推荐",
        summary_zh="按地点/距离或通勤、餐次与人数给出性价比与味道优先双方案。",
        tone=ToneStyle.HUMANIZED,
        tone_prompt=(
            "语气轻松可信：写清为什么适合这顿饭；人均与距离用事实；"
            "味道评价标注来源时间；避免绝对化「全网第一」。"
        ),
        memory_namespace="life.dining_reco",
        default_cadence="on_demand",
        cadence_options=("on_demand", "weekday_lunch"),
        required_fields=("location", "party_size", "meal_slot"),
        optional_fields=(
            "radius_km",
            "transit_max_min",
            "cuisine_prefs",
            "avoid_cuisines",
            "budget_cap",
        ),
        memory_keys=(
            "cuisine_prefs",
            "avoid_cuisines",
            "budget_cap",
            "dislike_places",
            "home_work_locs",
        ),
        deliverables=("性价比方案卡", "味道优先方案卡"),
        acceptance_criteria=(
            "给出默认两套方案",
            "味道优先人均不超过性价比方案的 3 倍",
            "满足距离或通勤约束",
        ),
        mcp_tools=("dining.search_poi", "dining.estimate_commute"),
        sample_description=(
            "当前位置附近 5 公里或地铁 30 分钟内，2 人，11 点左右吃午饭。"
            "给性价比与味道优先两套方案；味道案人均不超过性价比的 3 倍。"
        ),
    ),
    GoalKind.LEARN_TECH: GoalKindProfile(
        kind=GoalKind.LEARN_TECH,
        title_zh="建立一个长期目标",
        summary_zh="按周安排学技术、减肥等长期目标。每天可提交完成，每周人工验收；未完成则顺延后面的周。",
        tone=ToneStyle.RIGOROUS,
        tone_prompt="语气像带教：每天只给一个能做完的重点，写清做到什么算完成，不灌鸡汤。",
        memory_namespace="life.learn_tech",
        default_cadence="daily",
        cadence_options=("daily",),
        required_fields=("goal_theme", "tech_name", "week_count", "weekly_hours"),
        optional_fields=("current_level", "notify_email"),
        memory_keys=("goal_theme", "tech_name", "week_count", "weekly_hours", "current_level", "study"),
        deliverables=("任务清单", "每日完成", "每周验收"),
        acceptance_criteria=(
            "按填写的周数安排，每周一件可判断的交付",
            "每天可以提交当日完成",
            "未完成的一周不标记通过，并把后续周顺延",
        ),
        mcp_tools=(),
        sample_description="8 周学习 Python 数据处理。每周 6 小时。当前程度：了解。",
    ),
}


def get_profile(kind: GoalKind | str) -> GoalKindProfile:
    k = GoalKind(kind) if not isinstance(kind, GoalKind) else kind
    if k not in GOAL_KINDS:
        raise ValueError(f"不支持的 Goal 类型: {kind}")
    return GOAL_KINDS[k]


def require_kind(kind: GoalKind | str | None) -> GoalKind:
    if kind is None:
        raise ValueError("必须指定 kind，且仅为五类默认 Life Goal 之一")
    try:
        k = GoalKind(kind) if not isinstance(kind, GoalKind) else kind
    except ValueError as exc:
        raise ValueError(
            f"当前默认不支持该任务类型: {kind}。仅支持: {[x.value for x in GOAL_KINDS]}"
        ) from exc
    if k not in GOAL_KINDS:
        raise ValueError(f"当前默认不支持该任务类型: {kind}。仅支持: {[x.value for x in GOAL_KINDS]}")
    return k


def list_profiles() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in GOAL_KINDS.values():
        out.append(
            {
                "kind": p.kind.value,
                "title_zh": p.title_zh,
                "summary_zh": p.summary_zh,
                "tone": p.tone.value,
                "tone_prompt": p.tone_prompt,
                "memory_namespace": p.memory_namespace,
                "default_cadence": p.default_cadence,
                "cadence_options": list(p.cadence_options),
                "required_fields": list(p.required_fields),
                "optional_fields": list(p.optional_fields),
                "memory_keys": list(p.memory_keys),
                "deliverables": list(p.deliverables),
                "acceptance_criteria": list(p.acceptance_criteria),
                "mcp_tools": list(p.mcp_tools),
                "sample_description": p.sample_description,
            }
        )
    return out


def default_life_config(kind: GoalKind) -> dict[str, Any]:
    p = get_profile(kind)
    return {
        "kind": p.kind.value,
        "tone": p.tone.value,
        "tone_prompt": p.tone_prompt,
        "memory_namespace": p.memory_namespace,
        "cadence": p.default_cadence,
        "cadence_options": list(p.cadence_options),
        "preferences": {},
        "seen_ids": [],
    }


def strip_inbox_keep(cfg: dict[str, Any]) -> dict[str, Any]:
    """收件箱不再按条数截断，配置里的保留条数一律丢掉。"""
    cfg.pop("inbox_keep", None)
    prefs = cfg.get("preferences")
    if isinstance(prefs, dict):
        prefs.pop("inbox_keep", None)
    return cfg
