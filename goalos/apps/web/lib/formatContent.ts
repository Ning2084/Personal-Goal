/** 面向用户展示：去掉 Markdown 星号等不规则标记，转为可读纯文本/轻量 HTML */

import { cadenceLabel } from "@/lib/lifeGoalFields";

export const KIND_LABEL: Record<string, string> = {
  news_brief: "新闻报道",
  media_reco: "影视推荐",
  novel_reco: "小说推荐",
  trip_plan: "旅游规划",
  dining_reco: "饭馆推荐",
  learn_tech: "建立一个长期目标",
  daily_digest: "每日小结",
};

/** 收件箱只分三类：长期目标、各任务产出的计划、每日小结。 */
export function inboxCategoryId(kind: string | null | undefined): "goal" | "plan" | "digest" {
  if (kind === "daily_digest") return "digest";
  if (kind === "learn_tech") return "goal";
  return "plan";
}

export function inboxCategoryLabel(kind: string | null | undefined): string {
  const id = inboxCategoryId(kind);
  if (id === "goal") return "目标";
  if (id === "digest") return "每日小结";
  return "计划";
}

export function longGoalTitle(goal: {
  kind?: string | null;
  title: string;
  life_config?: Record<string, unknown> | null;
}): string {
  if (goal.kind !== "learn_tech") return goal.title;
  const cfg = goal.life_config || {};
  const study = cfg.study as { title?: string } | undefined;
  const prefs = (cfg.preferences || {}) as Record<string, unknown>;
  const weeks = Number(prefs.week_count || 0);
  if (!weeks) return String(prefs.title_phrase || prefs.goal_text || goal.title);
  const count = weeks;
  const phrase = String(prefs.title_phrase || "").trim().replace(/^[（(]+|[)）]+$/g, "");
  if (phrase) return `${count}周${phrase}`;
  const stored = (study?.title || goal.title || "").replace(/^(\d+周)\s*[（(]\s*(.+?)\s*[)）]\s*$/, "$1$2");
  if (stored) return stored;
  const text = String(prefs.goal_text || prefs.tech_name || "").trim();
  if (!text) return goal.title;
  return `${count}周${text}`;
}

export function kindLabel(kind: string | null | undefined): string {
  if (!kind) return "任务";
  return KIND_LABEL[kind] || kind;
}

/** 列表摘要：去掉 # * - | 等符号，压成一行可读短句 */
export function plainSummary(text: string | null | undefined, max = 120): string {
  if (!text) return "";
  let s = text
    .replace(/\*\*?/g, "")
    .replace(/^#+\s*/gm, "")
    .replace(/\|/g, " ")
    .replace(/^-{3,}$/gm, "")
    .replace(/^[-*]\s+/gm, "")
    .replace(/\n+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  s = s
    .replace(/\bweekly\b/gi, "每周")
    .replace(/\bbiweekly\b/gi, "每两周")
    .replace(/\bmonthly\b/gi, "每月");
  if (s.length > max) s = s.slice(0, max) + "…";
  return s;
}

const CN = "一二三四五六七八九";

/** 旧稿里可能还带着这句说明，展示时不再单独成行。 */
export const CARRY_LEAD = "同样操作继续执行，并在此基础上进一步深化。";

/**
 * 周期正文：有上周内容时第一章是「上周对比」，正文是一段话。
 * 去掉「相对上几期的变化」「新增」「上期有、本期未再出现」，并按留下的章节重排序号。
 */
/** 周期报道标题里的起点日，用于判断哪一期最早。立即报道不参与。 */
export function periodStartKey(title: string | null | undefined): string | null {
  const match = /^周期报道_(\d{4})\.(\d{1,2})\.(\d{1,2})/.exec(title || "");
  if (!match) return null;
  return `${match[1]}${match[2].padStart(2, "0")}${match[3].padStart(2, "0")}`;
}

export function isEarliestPeriodTitle(title: string, titles: Array<string | null | undefined>): boolean {
  const key = periodStartKey(title);
  if (!key) return false;
  const keys = titles.map(periodStartKey).filter((item): item is string => Boolean(item));
  if (!keys.length) return false;
  return key === keys.reduce((earliest, item) => (item < earliest ? item : earliest));
}

function normLine(value: string): string {
  return value
    .replace(/^[一二三四五六七八九十\d]+[、.．]\s*/, "")
    .replace(/\s+/g, "")
    .replace(/[。．.]+$/g, "")
    .trim();
}

function cleanUrl(url: string): string {
  return url.replace(/[。．.,，]+$/g, "").trim();
}

type DetailEvent = { title: string; urls: string[] };

/** 从「事件详述」取出每条事件的标题和来源链接。 */
export function extractDetailEvents(body: string): DetailEvent[] {
  const lines = body.replace(/\r\n/g, "\n").split("\n");
  let inDetail = false;
  const events: DetailEvent[] = [];
  let current: DetailEvent | null = null;
  for (const line of lines) {
    const text = line.trim();
    if (/^[一二三四五六七八九十]+[、.．]/.test(text)) {
      inDetail = /事件详述|逐条/.test(text);
      if (!inDetail) current = null;
      continue;
    }
    if (!inDetail) continue;
    const item = /^\d+[\.、．]\s*(.+)$/.exec(text);
    if (item) {
      current = { title: item[1].trim(), urls: [] };
      events.push(current);
      continue;
    }
    if (!current || !/^链接[:：]/.test(text)) continue;
    for (const url of text.match(/https?:\/\/[^\s）)]+/g) || []) {
      const cleaned = cleanUrl(url);
      if (cleaned && !current.urls.includes(cleaned)) current.urls.push(cleaned);
    }
  }
  return events;
}

/** 与上周报道共用来源链接的做法。返回上周的标题，不返回本期章节名。 */
export function practicesContinuedFromPrior(currentBody: string, priorBody: string): string[] {
  const prior = extractDetailEvents(priorBody);
  const current = extractDetailEvents(currentBody);
  const urlToTitle = new Map<string, string>();
  for (const event of prior) {
    for (const url of event.urls) urlToTitle.set(url, event.title);
  }
  const matched = new Set<string>();
  for (const event of current) {
    for (const url of event.urls) {
      const title = urlToTitle.get(url);
      if (title) matched.add(title);
    }
  }
  const seen = new Set<string>();
  const practices: string[] = [];
  for (const event of prior) {
    if (!matched.has(event.title) || seen.has(event.title)) continue;
    seen.add(event.title);
    practices.push(event.title);
  }
  return practices;
}

function outlineTitles(sections: { heading: string | null; lines: string[] }[]): Set<string> {
  const titles = new Set<string>(["事件列表", "事件详述", "逐条", "延续", "延续上周", "上周对比"].map(normLine));
  for (const section of sections) {
    if (!section.heading) continue;
    const label = section.heading.replace(/^[一二三四五六七八九十]+[、.．]\s*/, "");
    if (!/事件列表|事件详述|逐条/.test(label)) continue;
    for (const line of section.lines) {
      const item = /^\d+[\.、．]\s*(.+)$/.exec(line.trim());
      if (item) titles.add(normLine(item[1]));
    }
  }
  return titles;
}

export function normalizeCycleBody(raw: string, dropContinuation = false): string {
  const lines = raw.replace(/\r\n/g, "\n").split("\n");
  const isHeading = (s: string) => /^[一二三四五六七八九十]+[、.．]/.test(s);
  const sections: { heading: string | null; lines: string[] }[] = [];
  let current: { heading: string | null; lines: string[] } = { heading: null, lines: [] };
  for (const line of lines) {
    const t = line.trim();
    if (t === "相对上几期的变化") continue;
    if (isHeading(t)) {
      if (current.heading || current.lines.some((x) => x.trim())) sections.push(current);
      current = { heading: t, lines: [] };
    } else {
      current.lines.push(line);
    }
  }
  if (current.heading || current.lines.some((x) => x.trim())) sections.push(current);

  const labelOf = (heading: string) => heading.replace(/^[一二三四五六七八九十]+[、.．]\s*/, "").trim();
  const drop = (heading: string) => {
    const label = labelOf(heading);
    return (
      label.startsWith("新增") ||
      (dropContinuation && (label.startsWith("延续") || label.startsWith("上周对比"))) ||
      /未再出现|上期有/.test(label)
    );
  };
  const kept = sections.filter((s) => !s.heading || !drop(s.heading));
  const banned = outlineTitles(kept);
  const out: string[] = [];
  let n = 0;
  for (const section of kept) {
    if (!section.heading) {
      out.push(...section.lines);
      continue;
    }
    let label = labelOf(section.heading).replace(/（同一件事或同一推荐仍在）/g, "").trim();
    if (label.startsWith("延续") || label.startsWith("上周对比")) {
      const bits = section.lines
        .map((line) => line.replace(/^\s*[（(]\d+[）)]\s*/, "").trim())
        .filter((line) => line && normLine(line) !== normLine(CARRY_LEAD) && !banned.has(normLine(line)));
      if (!bits.length) continue;
      const paragraph = bits.length === 1 ? bits[0] : `${bits.join("；")}。`.replace(/。{2,}/g, "。");
      label = "上周对比";
      out.push(`${CN[n] || String(n + 1)}、${label}`);
      n += 1;
      out.push(paragraph);
      continue;
    }
    out.push(`${CN[n] || String(n + 1)}、${label}`);
    n += 1;
    out.push(...section.lines);
  }
  return out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

/**
 * 正文展示：转为简单 HTML（标题/段落/列表），不把 * # 原样甩给用户
 *
 * 间距规则：
 * - 第一章标题紧贴概要下方（无上间隙）；标题与条目、条目之间均无间隙
 * - 第二章标题与上方（第一章末条）必须有间隙
 */
export function bodyToSafeHtml(raw: string, dropContinuation = false): string {
  const lines = normalizeCycleBody(raw, dropContinuation).split("\n");
  const out: string[] = [];
  let inList = false;
  /** 1=事件列表（紧凑仅标题） 2=事件详述 3=延续上周 */
  let chapter: 0 | 1 | 2 | 3 = 0;
  let eventNo = 0;
  let firstHeading = true;
  let detailSources = false;
  const ch1Items: string[] = [];
  const sourceLines: string[] = [];

  const closeList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };

  const flushCh1 = () => {
    if (!ch1Items.length) return;
    out.push(
      `<div class="rb-ch1-list">${ch1Items.map((item) => `<div class="rb-ch1-item">${item}</div>`).join("")}</div>`
    );
    ch1Items.length = 0;
  };

  const flushSources = () => {
    if (!sourceLines.length) return;
    out.push(`<div class="rb-sources">${sourceLines.join("")}</div>`);
    sourceLines.length = 0;
  };

  const inline = (s: string) =>
    escapeHtml(
      s
        .replace(/\*\*(.+?)\*\*/g, "$1")
        .replace(/\*(.+?)\*/g, "$1")
        .replace(/`([^`]+)`/g, "$1")
    )
      .replace(/\bweekly\b/gi, "每周")
      .replace(/\bbiweekly\b/gi, "每两周")
      .replace(/\bmonthly\b/gi, "每月");

  const chapterHeading = (text: string, tight: boolean) =>
    `<h3 class="${tight ? "rb-ch1" : "rb-ch2"}">${inline(text)}</h3>`;

  /** 第一章若只有「1. 标题」这种条目，就按新闻立即报道的紧凑黑字列表排。 */
  const sectionIsTitleList = (start: number) => {
    let sawItem = false;
    for (let j = start + 1; j < lines.length; j++) {
      const s = lines[j].trim();
      if (!s || /^---+$/.test(s)) continue;
      if (/^[一二三四五六七八九十]+[、.．]/.test(s) || /^#{1,3}\s+/.test(s)) break;
      if (/^\d+[\.、．]\s+\S/.test(s)) {
        sawItem = true;
        continue;
      }
      return false;
    }
    return sawItem;
  };

  /** 新闻页标题下一行就是来源或链接时，这行是检索标题，不展示。 */
  const followedBySource = (start: number) => {
    for (let j = start + 1; j < lines.length && j < start + 6; j++) {
      const s = lines[j].trim();
      if (!s) continue;
      if (/^[（(]\d+[）)]/.test(s)) continue;
      return /^(来源|链接)[:：]/.test(s);
    }
    return false;
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const t = line.trim();
    if (!t || /^---+$/.test(t)) {
      closeList();
      continue;
    }
    const h = /^(#{1,3})\s+(.+)$/.exec(t);
    if (h) {
      flushCh1();
      flushSources();
      closeList();
      const level = Math.min(h[1].length + 1, 4);
      // 非一/二章标题：不加分割线
      out.push(
        `<h${level} class="rb-ch2">${inline(h[2])}</h${level}>`
      );
      continue;
    }
    // 兼容「一、事件列表」与「一、 事件列表」（顿号后可无空格）
    const zhH = /^([一二三四五六七八九十]+[、.．]\s*.+)$/.exec(t);
    if (zhH) {
      flushCh1();
      flushSources();
      closeList();
      const label = zhH[1];
      if (/延续|上周对比/.test(label)) chapter = 3;
      else if (/事件列表/.test(label) && sectionIsTitleList(i)) chapter = 1;
      else if (/事件详述|逐条/.test(label)) {
        chapter = 2;
        eventNo = 0;
      } else if (/详述/.test(label)) {
        chapter = 2;
        eventNo = 0;
      } else chapter = 0;
      detailSources = /事件详述/.test(label);
      out.push(chapterHeading(label, firstHeading));
      firstHeading = false;
      continue;
    }
    const subH = /^[（(]\d+[）)]\s*(.+)$/.exec(t);
    if (subH && chapter === 2) {
      flushCh1();
      closeList();
      if (detailSources && followedBySource(i)) continue;
      flushSources();
      out.push(`<h5 class="rb-ch2-sub">${inline(t)}</h5>`);
      continue;
    }
    if (chapter === 3) {
      flushCh1();
      flushSources();
      closeList();
      if (normLine(t) === normLine(CARRY_LEAD)) continue;
      out.push(`<p class="rb-compare">${inline(t)}</p>`);
      continue;
    }
    const itemH = /^(\d+[\.、．]\s*)(.+)$/.exec(t);
    if (itemH) {
      closeList();
      flushSources();
      if (chapter === 1) {
        ch1Items.push(inline(itemH[2]));
      } else if (chapter === 2) {
        flushCh1();
        eventNo += 1;
        out.push(
          `<h4 class="rb-event"><span class="rb-event-no">${eventNo}</span><span class="rb-event-title">${inline(itemH[2])}</span></h4>`
        );
      } else {
        flushCh1();
        out.push(`<h4 class="rb-ch2-item">${inline(itemH[2])}</h4>`);
      }
      continue;
    }
    if (/^[-*]\s+/.test(t)) {
      flushCh1();
      flushSources();
      if (!inList) {
        out.push('<ul class="my-2 list-disc space-y-1 pl-5">');
        inList = true;
      }
      out.push(`<li>${inline(t.replace(/^[-*]\s+/, ""))}</li>`);
      continue;
    }
    if (t.startsWith("|") && t.endsWith("|")) {
      flushCh1();
      flushSources();
      closeList();
      const cells = t
        .split("|")
        .map((c) => c.trim())
        .filter(Boolean)
        .filter((c) => !/^[-:]+$/.test(c));
      if (cells.length) {
        out.push(`<p class="my-1 text-sm text-ink/80">${cells.map(inline).join(" · ")}</p>`);
      }
      continue;
    }
    closeList();
    const linkLine = /^(来源|链接)[:：]\s*(.+)$/.exec(t);
    if (linkLine) {
      flushCh1();
      const label = linkLine[1];
      const rest = linkLine[2].trim();
      if (/^https?:\/\//i.test(rest)) {
        const href = escapeHtml(rest);
        sourceLines.push(
          `<p><span>${label}：</span><a href="${href}" target="_blank" rel="noreferrer">${href}</a></p>`
        );
      } else {
        sourceLines.push(`<p>${label}：${inline(rest)}</p>`);
      }
      continue;
    }
    if (chapter === 1) {
      continue;
    }
    flushCh1();
    flushSources();
    if (/^\d{1,2}月\d{1,2}日/.test(t)) {
      out.push(`<p class="mt-2 mb-0 leading-snug">${inline(t)}</p>`);
      continue;
    }
    if (/^(衣着：|在哪买：)/.test(t)) {
      out.push(`<p class="mt-0 mb-1 leading-snug">${inline(t)}</p>`);
      continue;
    }
    out.push(`<p class="my-2 leading-relaxed text-ink/85">${inline(t)}</p>`);
  }
  flushCh1();
  closeList();
  flushSources();
  return out.join("") || `<p>${inline(raw)}</p>`;
}

function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export function formatCadenceZh(v: string | undefined | null): string {
  if (!v) return "";
  return cadenceLabel(v);
}
