"use client";

import { clsx } from "clsx";
import { bodyToSafeHtml } from "@/lib/formatContent";

/** 收件箱正文：渲染为可读排版，不展示原始 * # 标记 */
export function ResultBody({
  body,
  wide = false,
  dropContinuation = false,
}: {
  body: string;
  wide?: boolean;
  dropContinuation?: boolean;
}) {
  return (
    <div
      className={clsx(
        "result-body text-sm text-ink/85 [&_.rb-ch1-list]:font-normal [&_.rb-ch1-list]:text-ink",
        wide && "plan-columns"
      )}
      dangerouslySetInnerHTML={{ __html: bodyToSafeHtml(body, dropContinuation) }}
    />
  );
}
