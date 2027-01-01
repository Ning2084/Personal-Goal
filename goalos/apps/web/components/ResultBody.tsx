"use client";

import { ChatMarkdown } from "@/components/ChatMarkdown";
import { normalizeCycleBody } from "@/lib/formatContent";

/** 任务侧栏、收件箱和清单里打开的正文，按聊天同一套 Markdown 排版。 */
export function ResultBody({
  body,
  dropContinuation = false,
}: {
  body: string;
  dropContinuation?: boolean;
}) {
  const text = promoteSectionHeadings(dropContinuation ? normalizeCycleBody(body, true) : body);
  return <ChatMarkdown text={text} />;
}

function promoteSectionHeadings(raw: string): string {
  return raw
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      if (trimmed.length > 28 || /[。！？]/.test(trimmed)) return line;
      if (!/^[一二三四五六七八九十]+[、.．]\s*\S+$/.test(trimmed)) return line;
      return `## ${trimmed.replace(/^[一二三四五六七八九十]+[、.．]\s*/, "")}`;
    })
    .join("\n");
}
