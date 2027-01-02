"""按任务关注主题过滤候选文章与热搜，避免跑题硬拗与「无信息」假条目。"""

from __future__ import annotations

import re

# 主题 → 命中词（标题/热搜至少命中其一才算相关）
TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "粮食安全": (
        "粮食",
        "粮价",
        "米价",
        "稻",
        "麦",
        "小麦",
        "玉米",
        "大豆",
        "耕地",
        "农田",
        "高标准农田",
        "农业",
        "农村",
        "农资",
        "化肥",
        "农药",
        "种业",
        "种子",
        "夏粮",
        "秋粮",
        "春耕",
        "冬小麦",
        "保供",
        "稳产",
        "产量",
        "播种",
        "农户",
        "三农",
        "食品安全",
        "食安",
        "农残",
        "兽药",
        "进口粮",
        "储备粮",
        "收储",
        "最低收购价",
        "粮油",
        "面粉",
        "食用油",
        "菜籽",
        "油菜",
        "饲料",
        "农机",
        "水利",
        "干旱",
        "洪涝",
        "虫灾",
        "寒潮",
        "低温",
        "冻害",
        "寒冻害",
        "智慧农业",
        "科技特派员",
        "有奖征集",
        "质量安全",
    ),
    "金融": ("金融", "银行", "理财", "利率", "信贷", "股市", "A股", "基金", "保险", "支付", "汇率"),
    "房价": (
        "房价",
        "楼市",
        "房地产",
        "房贷",
        "二手房",
        "新房",
        "租金",
        "土拍",
        "公积金",
        "商品房",
        "房价指数",
        "成交套",
        "成交量",
        "限购",
        "房企",
        "保交楼",
        "住房公积金",
        "住建",
        "购房",
        "卖房",
        "学区房",
        "法拍房",
        "房价环比",
        "房价同比",
        "楼盘",
        "拿地",
    ),
    "AI": ("AI", "人工智能", "大模型", "算力", "芯片", "机器学习", "生成式"),
    "大模型": ("大模型", "AI", "人工智能", "ChatGPT", "DeepSeek", "算力"),
}

# 主题专属列表页（提高命中率，避免首页娱乐噪声占满候选）
TOPIC_LISTING_URLS: dict[str, tuple[tuple[str, str], ...]] = {
    "AI": (
        ("新浪科技", "https://tech.sina.com.cn/"),
        ("新华网科技", "https://www.news.cn/tech/"),
        ("中国新闻网科技", "https://www.chinanews.com.cn/tech/"),
    ),
    "粮食安全": (
        ("农业农村部新闻", "https://www.moa.gov.cn/xw/"),
        ("农业农村部最新发布", "https://www.moa.gov.cn/xw/zxfb/"),
        ("农业农村部动态", "https://www.moa.gov.cn/xw/zwdt/"),
        ("国家统计局要闻", "https://www.stats.gov.cn/xw/szyw/"),
        ("发改委新闻", "https://www.ndrc.gov.cn/xwdt/xwfb/"),
        ("中国政府网要闻", "https://www.gov.cn/yaowen/liebiao/"),
        ("新华网财经", "https://www.news.cn/fortune/"),
        ("人民网财经", "http://finance.people.com.cn/"),
    ),
    "房价": (
        ("国家统计局要闻", "https://www.stats.gov.cn/xw/szyw/"),
        ("发改委新闻", "https://www.ndrc.gov.cn/xwdt/xwfb/"),
        ("中国政府网要闻", "https://www.gov.cn/yaowen/liebiao/"),
        ("新华网财经", "https://www.news.cn/fortune/"),
        ("人民网房产", "http://house.people.com.cn/"),
        ("新浪房产", "https://news.sina.com.cn/"),
        ("澎湃新闻", "https://www.thepaper.cn/"),
        ("界面新闻", "https://www.jiemian.com/"),
    ),
}

EMPTY_PLACEHOLDER_MARKERS = (
    "无新增",
    "没有一条",
    "未检索到",
    "检索结果与主题无关",
    "与主题无关",
    "本期不输出",
    "暂无通过核验",
    "均无新增公开信息",
    "不做牵强",
    "没有需要据此",
    "因此本期不输出任何事件",
)

# 报道正文禁止的不确定/空转收尾（只写已披露事实、措施、成效与研判）
UNCERTAIN_CLAIM_MARKERS = (
    "尚无公开结果",
    "尚无公开信息",
    "尚无公开",
    "尚无灾情",
    "尚无应对",
    "尚无查处",
    "尚无具体",
    "尚不清楚",
    "尚不明朗",
    "暂无公开",
    "暂无结果",
    "暂无信息",
    "不清楚",
    "不知道",
    "不明白",
    "无法确认",
    "有待观察",
    "有待进一步",
    "目前尚无",
    "具体配套措施和明年生产目标尚无",
    "查处结果尚无",
    "成效尚无",
    "损失和应对成效的公开结果",
)


def contains_uncertain_claim(text: str) -> bool:
    t = text or ""
    return any(m in t for m in UNCERTAIN_CLAIM_MARKERS)


def scrub_uncertain_sentences(text: str) -> str:
    """删掉含不确定表述的句子，保留已有事实叙述。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    # 按中文句号/问叹号切分，保留分隔符后重组
    parts = re.split(r"(?<=[。！？；])", raw)
    kept: list[str] = []
    for p in parts:
        s = p.strip()
        if not s:
            continue
        if contains_uncertain_claim(s):
            continue
        kept.append(s)
    out = "".join(kept).strip()
    # 若整段都是不确定收尾，至少去掉标记短语后返回（避免整篇被清空）
    if not out and raw:
        cleaned = raw
        for m in sorted(UNCERTAIN_CLAIM_MARKERS, key=len, reverse=True):
            cleaned = cleaned.replace(m, "")
        out = re.sub(r"[，、；：\s]+(?=[。！？]|$)", "", cleaned).strip("，、；： 。")
        out = out.strip()
    return out

# 公民向报道禁止的不确定收尾/搪塞表述
UNCERTAIN_CLAIM_MARKERS = (
    "尚无公开结果",
    "尚无公开信息",
    "尚无公开",
    "尚无灾情",
    "尚无应对",
    "尚无查处",
    "尚无具体",
    "尚不清楚",
    "尚不明朗",
    "不清楚",
    "不知道",
    "不明白",
    "无法确认",
    "有待观察",
    "有待进一步",
    "暂无公开结果",
    "暂无公开信息",
    "目前尚无",
    "目前还没有公开",
    "具体配套措施和明年生产目标尚无",
    "查处结果尚无",
)


def topic_parts(topics: str) -> list[str]:
    raw = (topics or "").strip()
    raw = re.sub(r"(?:人工智能|大模型|(?<![a-z])AI(?![a-z]))(?:产业|行业|领域|技术)?", "AI", raw, flags=re.I)
    return [p.strip() for p in re.split(r"[、,，/\|]+", raw) if p.strip()]


def topic_keywords(topics: str) -> tuple[str, ...]:
    keys: list[str] = []
    for p in topic_parts(topics):
        if p in TOPIC_KEYWORDS:
            keys.extend(TOPIC_KEYWORDS[p])
        else:
            keys.append(p)
            if "粮" in p or "农" in p or "食安" in p:
                keys.extend(TOPIC_KEYWORDS["粮食安全"])
            if "房" in p or "楼" in p:
                keys.extend(TOPIC_KEYWORDS["房价"])
    seen: set[str] = set()
    out: list[str] = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return tuple(out) if out else (topics.strip(),) if topics.strip() else ("综合",)


def text_matches_topics(text: str, topics: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    keys = topic_keywords(topics)
    if keys == ("综合",):
        return True
    return any(k and k in t for k in keys)


def is_empty_placeholder(text: str) -> bool:
    """模型常写的「本周无相关信息」假条目。"""
    t = text or ""
    return any(m in t for m in EMPTY_PLACEHOLDER_MARKERS)


def is_substantive_topic_event(title: str, brief: str, detail: str, topics: str) -> bool:
    """真实主题报道：贴合主题，且不是「无信息」占位。"""
    blob = f"{title} {brief} {detail}"
    if is_empty_placeholder(blob):
        return False
    return text_matches_topics(blob, topics)


def filter_texts_by_topic(items: list[str], topics: str, *, limit: int = 20) -> list[str]:
    hit = [x for x in items if text_matches_topics(x, topics) and not is_empty_placeholder(x)]
    return hit[:limit]


def filter_candidates_by_topic(cands: list, topics: str, *, limit: int = 40) -> list:
    """只保留标题命中主题的候选；不再用跑题首页文章回填。"""
    if not cands:
        return []
    hit = [
        c
        for c in cands
        if text_matches_topics(getattr(c, "title", "") or "", topics)
        and not is_empty_placeholder(getattr(c, "title", "") or "")
    ]
    return hit[:limit]


def extra_listings_for_topics(topics: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for p in topic_parts(topics):
        for name, url in TOPIC_LISTING_URLS.get(p, ()):
            if url in seen:
                continue
            seen.add(url)
            out.append((name, url))
        if "粮" in p or "农" in p:
            for name, url in TOPIC_LISTING_URLS.get("粮食安全", ()):
                if url not in seen:
                    seen.add(url)
                    out.append((name, url))
        if "房" in p or "楼" in p:
            for name, url in TOPIC_LISTING_URLS.get("房价", ()):
                if url not in seen:
                    seen.add(url)
                    out.append((name, url))
    return out
