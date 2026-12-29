/** 五类任务字段：中文标签、控件类型与选项（创建页结构化表单用） */

export type FieldControl = "text" | "textarea" | "number" | "select" | "chips" | "datetime";

export type FieldMeta = {
  key: string;
  label: string;
  hint?: string;
  control: FieldControl;
  options?: string[];
  /** select 存值与展示文案分离时使用 */
  optionPairs?: Array<{ value: string; label: string }>;
  placeholder?: string;
  /** chips：提供「其他」并允许自定义输入 */
  allowOther?: boolean;
  min?: number;
  max?: number;
};

const CADENCE_LABEL: Record<string, string> = {
  weekly: "每周",
  biweekly: "每两周",
  monthly: "每月",
  bimonthly: "每两月",
  quarterly: "每季度",
  semiannual: "每半年",
  event: "按行程事件",
  on_demand: "按需",
  weekday_lunch: "工作日午餐",
  daily: "每天",
};

export function cadenceLabel(v: string): string {
  return CADENCE_LABEL[v] || v;
}

/** 各字段元数据（跨任务复用） */
export const FIELD_META: Record<string, FieldMeta> = {
  topics: {
    key: "topics",
    label: "关注主题",
    hint: "必选至少一项；选「其他」可自行填写",
    control: "chips",
    options: ["粮食安全", "房价", "AI/具身智能", "股市", "其他"],
    allowOther: true,
  },
  sources: {
    key: "sources",
    label: "官方来源",
    hint: "必选至少一项",
    control: "chips",
    options: ["新闻联播", "新华社", "人民日报", "央视新闻"],
  },
  exclude_keywords: {
    key: "exclude_keywords",
    label: "排除关键词",
    control: "text",
    placeholder: "如：娱乐八卦、荐股广告",
  },
  cadence: {
    key: "cadence",
    label: "推送周期",
    control: "select",
  },
  region: {
    key: "region",
    label: "地域范围",
    hint: "默认中国",
    control: "select",
    optionPairs: [
      { value: "中国", label: "中国" },
      { value: "美国", label: "美国" },
      { value: "国际", label: "国际" },
    ],
  },
  language: {
    key: "language",
    label: "内容语言",
    hint: "决定检索与汇总呈现的语言",
    control: "select",
    optionPairs: [
      { value: "中文", label: "中文 — 检索与汇总均为中文" },
      { value: "英文", label: "英文 — 检索与汇总均为英文" },
      { value: "中英对照", label: "中英对照 — 英文一段，中文一段" },
    ],
  },
  media_types: {
    key: "media_types",
    label: "影视类型",
    hint: "不选则电影、电视剧、纪录片都可以",
    control: "chips",
    options: ["电影", "电视剧", "纪录片"],
  },
  reco_count: {
    key: "reco_count",
    label: "推荐数量",
    hint: "默认 5 条。不改就按 5 条推荐：不够按实际条数，多了按排名只留前 5 条。不填则不限定条数；填写后本期按这个数量生成，不够按实际，多了按排名截断。",
    control: "number",
    placeholder: "5",
    min: 1,
    max: 20,
  },
  genres: {
    key: "genres",
    label: "偏好题材",
    hint: "不选则不限题材",
    control: "chips",
    options: ["科幻", "悬疑", "推理", "剧情", "喜剧", "爱情", "历史", "奇幻"],
  },
  avoid_genres: {
    key: "avoid_genres",
    label: "不想看的题材",
    control: "chips",
    options: ["恐怖", "无脑爽文", "过度血腥", "纯虐恋"],
  },
  hot_count: {
    key: "hot_count",
    label: "热点推荐数量",
    control: "number",
    placeholder: "例如 1",
  },
  niche_count: {
    key: "niche_count",
    label: "小众推荐数量",
    control: "number",
    placeholder: "例如 1",
  },
  seen_titles: {
    key: "seen_titles",
    label: "已看过 / 已读过",
    control: "textarea",
    placeholder: "每行一个标题，后续可继续补充",
  },
  length_pref: {
    key: "length_pref",
    label: "篇幅偏好",
    control: "select",
    options: ["短篇", "中长篇", "长篇"],
  },
  destination: {
    key: "destination",
    label: "抵达城市",
    hint: "必填",
    control: "text",
    placeholder: "例如：大连",
  },
  origin: {
    key: "origin",
    label: "出发城市",
    hint: "必填",
    control: "text",
    placeholder: "例如：北京",
  },
  depart_at: {
    key: "depart_at",
    label: "出发时间",
    hint: "精确到小时",
    control: "datetime",
  },
  return_at: {
    key: "return_at",
    label: "返程时间",
    hint: "精确到小时",
    control: "datetime",
  },
  party_size: {
    key: "party_size",
    label: "人数",
    control: "number",
    placeholder: "例如 2",
  },
  budget_cny: {
    key: "budget_cny",
    label: "总预算（元）",
    hint: "必填，按整次出行",
    control: "number",
    placeholder: "例如 8000",
  },
  goal_text: {
    key: "goal_text",
    label: "目标",
    control: "text",
    placeholder: "学一门技术agent,减肥10kg",
  },
  goal_theme: {
    key: "goal_theme",
    label: "目标类型",
    control: "select",
    options: ["学技术", "减肥", "生活", "其他"],
  },
  tech_name: {
    key: "tech_name",
    label: "具体内容",
    control: "text",
    placeholder: "例如 PostgreSQL，或每周减 0.5 公斤",
  },
  week_count: {
    key: "week_count",
    label: "周数",
    hint: "按周计算",
    control: "number",
    placeholder: "例如 8",
    min: 2,
    max: 24,
  },
  daily_focus: {
    key: "daily_focus",
    label: "每天发送任务重点",
    hint: "可选。按每周要完成的事，每天发一条新的重点，不重复。这一周超时还没核对就不再发；提前核对完成后，改为发下一周。发到已设置的邮箱。",
    control: "text",
  },
  weekly_hours: {
    key: "weekly_hours",
    label: "每周小时数",
    control: "number",
    placeholder: "例如 6",
  },
  current_level: {
    key: "current_level",
    label: "当前程度",
    control: "select",
    options: ["了解", "熟悉", "精通"],
  },
  notify_email: {
    key: "notify_email",
    label: "提醒邮箱",
    hint: "留空则使用登录邮箱",
    control: "text",
    placeholder: "name@example.com",
  },
  follow_reminders: {
    key: "follow_reminders",
    label: "出行提醒",
    hint: "出发前一周起，每天自动发送未来一周天气，并提醒需预约的景点",
    control: "select",
    optionPairs: [
      { value: "关闭", label: "关闭" },
      { value: "开启", label: "开启" },
    ],
  },
  pace: {
    key: "pace",
    label: "节奏",
    control: "select",
    options: ["轻松休闲", "紧凑打卡", "深度慢游"],
  },
  interests: {
    key: "interests",
    label: "行程偏好",
    control: "text",
    placeholder: "例如：海边、博物馆、美食，必去或避开",
  },
  hotel_prefs: {
    key: "hotel_prefs",
    label: "住宿偏好",
    control: "text",
    placeholder: "例如：近地铁、含早、安静",
  },
  transport_prefs: {
    key: "transport_prefs",
    label: "交通偏好",
    control: "chips",
    options: ["高铁", "飞机", "自驾", "大巴"],
  },
  refresh_offsets: {
    key: "refresh_offsets",
    label: "报价刷新节点",
    control: "text",
    placeholder: "例如：出发前 7 天、3 天",
  },
  location: {
    key: "location",
    label: "当前位置 / 商圈",
    hint: "可定位当前位置，也可直接填写",
    control: "text",
    placeholder: "定位后会填入地址，也可手写商圈",
  },
  meal_slot: {
    key: "meal_slot",
    label: "餐次",
    control: "select",
    options: ["午饭", "晚饭", "早茶 / brunch", "夜宵"],
  },
  radius_km: {
    key: "radius_km",
    label: "距离上限（公里）",
    control: "number",
    placeholder: "例如 5",
  },
  transit_max_min: {
    key: "transit_max_min",
    label: "通勤上限（分钟）",
    control: "number",
    placeholder: "例如 30",
  },
  cuisine_prefs: {
    key: "cuisine_prefs",
    label: "口味偏好",
    control: "chips",
    options: ["川菜", "粤菜", "日料", "火锅", "面食", "轻食", "海鲜"],
  },
  avoid_cuisines: {
    key: "avoid_cuisines",
    label: "不想吃的",
    control: "chips",
    options: ["香菜", "过辣", "重油", "内脏"],
  },
  budget_cap: {
    key: "budget_cap",
    label: "人均预算上限（元）",
    control: "number",
    placeholder: "例如 80",
  },
};

export function fieldMeta(key: string, cadenceOptions?: string[]): FieldMeta {
  const base = FIELD_META[key] || {
    key,
    label: key,
    control: "text" as const,
    placeholder: key,
  };
  if (key === "cadence" && cadenceOptions?.length) {
    return {
      ...base,
      options: cadenceOptions.map((c) => cadenceLabel(c)),
      // store raw cadence values via parallel map in UI
    };
  }
  return base;
}

/** 把表单值拼成自然语言描述，供后端 DeepSeek parse_goal */
export function buildDescription(
  titleZh: string,
  values: Record<string, string | string[] | number | boolean | undefined>,
  fieldOrder: string[]
): string {
  const parts: string[] = [`任务类型：${titleZh}。`];
  for (const key of fieldOrder) {
    const raw = values[key];
    if (raw === undefined || raw === "" || raw === false || (Array.isArray(raw) && !raw.length)) continue;
    const meta = FIELD_META[key] || { label: key };
    let text: string;
    if (Array.isArray(raw)) {
      text = raw.filter((x) => x && x !== "其他").join("、");
      if (!text) continue;
    } else if (typeof raw === "boolean") {
      text = "开启";
    } else {
      text = String(raw);
    }
    parts.push(`${meta.label}：${text}。`);
  }
  return parts.join(" ");
}

/** 推荐数量可空；填写时须为 1–20 的整数。 */
export function invalidRecoCount(raw: string | string[] | number | boolean | undefined): string | null {
  if (raw === undefined || raw === "" || raw === false || Array.isArray(raw)) return null;
  const n = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isInteger(n) || n < 1 || n > 20) {
    return "推荐数量请填 1 到 20 的整数，或不填。";
  }
  return null;
}

export function collectPreferences(
  values: Record<string, string | string[] | number | boolean | undefined>,
  keys: string[]
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const key of keys) {
    const raw = values[key];
    if (raw === undefined || raw === "" || raw === false || (Array.isArray(raw) && !raw.length)) continue;
    if (Array.isArray(raw)) {
      const cleaned = raw.filter((x) => x && x !== "其他");
      if (!cleaned.length) continue;
      out[key] = cleaned;
    } else {
      out[key] = raw;
    }
  }
  return out;
}
