/** 聊天正文：按常见对话产品的 Markdown 排版解析，文本节点保持纯文本，链接只允许 http(s) 与 mailto。 */

export type Inline =
  | { k: "t"; v: string }
  | { k: "b"; c: Inline[] }
  | { k: "i"; c: Inline[] }
  | { k: "s"; c: Inline[] }
  | { k: "c"; v: string }
  | { k: "a"; href: string; c: Inline[] };

export type Block =
  | { k: "p"; lines: Inline[][] }
  | { k: "h"; n: 1 | 2 | 3 | 4; c: Inline[] }
  | { k: "ul"; items: ListItem[] }
  | { k: "ol"; items: ListItem[] }
  | { k: "quote"; blocks: Block[] }
  | { k: "code"; lang: string; text: string }
  | { k: "hr" }
  | { k: "table"; head: Inline[][]; rows: Inline[][][] };

export type ListItem = { lines: Inline[][]; nested?: Block };

const LIST_RE = /^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)$/;
const HR_RE = /^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$/;
const TABLE_SEP = /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/;

export function parseChatMarkdown(raw: string): Block[] {
  const lines = raw.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    if (line.trimStart().startsWith("```")) {
      const fence = readFence(lines, i);
      blocks.push(fence.block);
      i = fence.next;
      continue;
    }
    if (isTableStart(lines, i)) {
      const table = readTable(lines, i);
      blocks.push(table.block);
      i = table.next;
      continue;
    }
    const heading = /^(#{1,4})\s+(.+?)\s*#*$/.exec(line.trim());
    if (heading) {
      blocks.push({ k: "h", n: heading[1].length as 1 | 2 | 3 | 4, c: parseInlines(heading[2]) });
      i += 1;
      continue;
    }
    if (HR_RE.test(line.trim())) {
      blocks.push({ k: "hr" });
      i += 1;
      continue;
    }
    if (line.trimStart().startsWith(">")) {
      const quote = readQuote(lines, i);
      blocks.push(quote.block);
      i = quote.next;
      continue;
    }
    if (LIST_RE.test(line)) {
      const list = readList(lines, i, indentWidth(line));
      blocks.push(list.block);
      i = list.next;
      continue;
    }
    const para: Inline[][] = [];
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines, i)) {
      para.push(parseInlines(lines[i].trim()));
      i += 1;
    }
    if (para.length) blocks.push({ k: "p", lines: para });
  }
  return blocks;
}

function isBlockStart(lines: string[], i: number): boolean {
  const line = lines[i];
  const trimmed = line.trim();
  if (trimmed.startsWith("```") || trimmed.startsWith(">")) return true;
  if (/^#{1,4}\s+/.test(trimmed) || HR_RE.test(trimmed)) return true;
  if (LIST_RE.test(line) && indentWidth(line) === 0) return true;
  if (isTableStart(lines, i)) return true;
  return false;
}

function indentWidth(line: string): number {
  const spaces = /^[ \t]*/.exec(line)?.[0] || "";
  return spaces.replace(/\t/g, "  ").length;
}

function readFence(lines: string[], start: number): { block: Block; next: number } {
  const open = lines[start].trimStart();
  const lang = open.slice(3).trim();
  const body: string[] = [];
  let i = start + 1;
  while (i < lines.length && !lines[i].trimStart().startsWith("```")) {
    body.push(lines[i]);
    i += 1;
  }
  const closed = i < lines.length;
  return { block: { k: "code", lang, text: body.join("\n") }, next: closed ? i + 1 : i };
}

function isTableStart(lines: string[], i: number): boolean {
  const head = lines[i]?.trim() || "";
  const sep = lines[i + 1]?.trim() || "";
  return head.includes("|") && TABLE_SEP.test(sep);
}

function splitRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

function readTable(lines: string[], start: number): { block: Block; next: number } {
  const head = splitRow(lines[start]).map(parseInlines);
  let i = start + 2;
  const rows: Inline[][][] = [];
  while (i < lines.length && lines[i].trim().includes("|") && !lines[i].trimStart().startsWith("```")) {
    rows.push(splitRow(lines[i]).map(parseInlines));
    i += 1;
  }
  return { block: { k: "table", head, rows }, next: i };
}

function readQuote(lines: string[], start: number): { block: Block; next: number } {
  const inner: string[] = [];
  let i = start;
  while (i < lines.length && lines[i].trimStart().startsWith(">")) {
    inner.push(lines[i].trimStart().replace(/^>\s?/, ""));
    i += 1;
  }
  return { block: { k: "quote", blocks: parseChatMarkdown(inner.join("\n")) }, next: i };
}

function readList(lines: string[], start: number, base: number): { block: Block; next: number } {
  const ordered = /^\s*\d+[.)]\s+/.test(lines[start]);
  const items: ListItem[] = [];
  let i = start;
  while (i < lines.length) {
    if (!lines[i].trim()) {
      const next = lines[i + 1] || "";
      const nextMatch = LIST_RE.exec(next);
      const nextOrdered = Boolean(nextMatch && /^\d/.test(nextMatch[2]));
      if (nextMatch && indentWidth(next) === base && nextOrdered === ordered) {
        i += 1;
        continue;
      }
      break;
    }
    const match = LIST_RE.exec(lines[i]);
    const width = indentWidth(lines[i]);
    if (match && width === base) {
      items.push({ lines: [parseInlines(match[4])] });
      i += 1;
      continue;
    }
    if (match && width > base && items.length) {
      const nested = readList(lines, i, width);
      items[items.length - 1].nested = nested.block;
      i = nested.next;
      continue;
    }
    if (!match && width > base && items.length) {
      items[items.length - 1].lines.push(parseInlines(lines[i].trim()));
      i += 1;
      continue;
    }
    break;
  }
  return { block: { k: ordered ? "ol" : "ul", items }, next: i };
}

export function parseInlines(input: string): Inline[] {
  const out: Inline[] = [];
  let i = 0;
  const pushText = (v: string) => {
    if (!v) return;
    const last = out[out.length - 1];
    if (last?.k === "t") last.v += v;
    else out.push({ k: "t", v });
  };
  while (i < input.length) {
    if (input.startsWith("`", i)) {
      const end = input.indexOf("`", i + 1);
      if (end > i + 1) {
        out.push({ k: "c", v: input.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }
    const link = /^\[([^\]]+)\]\(([^)\s]+)\)/.exec(input.slice(i));
    if (link) {
      const href = safeHref(link[2]);
      if (href) {
        out.push({ k: "a", href, c: parseInlines(link[1]) });
        i += link[0].length;
        continue;
      }
    }
    const auto = /^https?:\/\/[^\s<]+/.exec(input.slice(i));
    if (auto) {
      const href = auto[0].replace(/[.,，。、；;:!?）)]+$/, "");
      out.push({ k: "a", href, c: [{ k: "t", v: href }] });
      i += href.length;
      continue;
    }
    const wrapped = readWrap(input, i);
    if (wrapped) {
      out.push(wrapped.node);
      i = wrapped.next;
      continue;
    }
    pushText(input[i]);
    i += 1;
  }
  return out;
}

function readWrap(input: string, i: number): { node: Inline; next: number } | null {
  const pairs: [string, Inline["k"]][] = [
    ["**", "b"],
    ["__", "b"],
    ["~~", "s"],
    ["*", "i"],
  ];
  for (const [mark, kind] of pairs) {
    if (!input.startsWith(mark, i)) continue;
    if (mark === "*" && input.startsWith("**", i)) continue;
    if (mark === "__" && i > 0 && /[\w]/.test(input[i - 1] || "")) continue;
    const end = findCloser(input, i + mark.length, mark);
    if (end < 0) continue;
    const inner = input.slice(i + mark.length, end);
    if (!inner.trim()) continue;
    if (kind === "b") return { node: { k: "b", c: parseInlines(inner) }, next: end + mark.length };
    if (kind === "s") return { node: { k: "s", c: parseInlines(inner) }, next: end + mark.length };
    return { node: { k: "i", c: parseInlines(inner) }, next: end + mark.length };
  }
  return null;
}

function findCloser(input: string, from: number, mark: string): number {
  let i = from;
  while (i < input.length) {
    if (input.startsWith("`", i)) {
      const end = input.indexOf("`", i + 1);
      if (end < 0) return -1;
      i = end + 1;
      continue;
    }
    if (input.startsWith(mark, i)) {
      if ((mark === "*" || mark === "_") && input.startsWith(mark + mark, i)) {
        i += 2;
        continue;
      }
      return i;
    }
    i += 1;
  }
  return -1;
}

export function safeHref(url: string): string | null {
  const value = url.trim();
  if (/^https?:\/\//i.test(value)) return value;
  if (/^mailto:[^\s]+$/i.test(value)) return value;
  return null;
}
