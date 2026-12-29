"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { riskLabel } from "@/lib/labels";
import { zhText, zhToolName } from "@/lib/zh";

export default function ToolsPage() {
  const [tools, setTools] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    api.listTools().then(setTools).catch(() => setTools([]));
  }, []);

  return (
    <div className="space-y-8">
      <div className="flex items-end justify-between border-b border-line pb-5">
        <div>
          <h1 className="page-title">工具</h1>
          <p className="page-lead">系统可用的能力。高风险操作执行前会请你确认。</p>
        </div>
        <span className="rounded-full bg-[#EFEAE2] px-2 py-0.5 font-mono text-[11px] tabular-nums text-faint">
          {tools.length}
        </span>
      </div>
      <div className="space-y-2.5">
        {tools.map((t) => (
          <article key={String(t.name)} className="rounded-card border border-line bg-sheet px-4 py-4 shadow-paper">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-base font-medium text-ink">{zhToolName(String(t.name))}</h2>
              <span className="shrink-0 rounded-full bg-[#EFEAE2] px-2 py-0.5 font-mono text-[11px] text-muted">
                {riskLabel(String(t.risk_level))}
              </span>
            </div>
            <p className="mt-2 max-w-[68ch] text-sm leading-relaxed text-ink/80">{zhText(String(t.description || ""))}</p>
            <p className="mt-2 text-sm text-muted">可能产生副作用：{t.side_effect ? "是" : "否"}</p>
          </article>
        ))}
        {!tools.length && (
          <p className="rounded-card border border-dashed border-[#D6D0C4] px-4 py-8 text-sm text-faint">暂无工具数据。</p>
        )}
      </div>
    </div>
  );
}
