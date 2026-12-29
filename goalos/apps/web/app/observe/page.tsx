"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, CardTitle } from "@/components/ui/card";
import { statusLabel } from "@/lib/labels";
import { zhToolName } from "@/lib/zh";

type Metric = {
  group: string;
  label: string;
  available: boolean;
  value: string | null;
  detail: string;
};

type Dashboard = {
  langfuse: { enabled: boolean; host: string };
  metrics: Metric[];
  agent_runs: Array<{
    id: string;
    goal_title: string;
    agent_name: string;
    status: string;
    steps: number;
    error?: string | null;
    at?: string | null;
  }>;
  tool_uses: Array<{
    id: string;
    goal_title: string;
    tool_name: string;
    status: string;
    duration_ms?: number | null;
    at?: string | null;
  }>;
};

const GROUPS = ["任务", "Agent", "工具", "记忆", "系统"];

export default function ObservePage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .observe()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(String((e as Error).message || e)));
  }, []);

  return (
    <div className="space-y-8">
      <div className="border-b border-line pb-5">
        <h1 className="page-title">观测</h1>
        <p className="page-lead">
          覆盖任务、Agent、工具、记忆和系统指标。有记录的显示数值；系统没有采集的标为未采集，不写成 0。
          {data?.langfuse.enabled
            ? ` 同一执行也会写入 Langfuse（${data.langfuse.host}）。`
            : " Langfuse 密钥未就绪时，这页仍使用本库记录。"}
        </p>
      </div>
      {error && <Card className="text-amber">{error}</Card>}
      {!data && !error && <Card>正在汇总…</Card>}
      {data &&
        GROUPS.map((group) => {
          const rows = data.metrics.filter((m) => m.group === group);
          return (
            <section key={group} className="space-y-3">
              <h2 className="text-base font-medium text-ink">{group}</h2>
              <div className="panel divide-y divide-line">
                {rows.map((m) => (
                  <div key={m.label} className="grid gap-1 px-4 py-3 sm:grid-cols-[11rem_7rem_1fr] sm:items-baseline sm:gap-4">
                    <div className="text-sm text-ink">{m.label}</div>
                    <div className={`font-mono text-sm font-medium tabular-nums ${m.available ? "text-ink" : "text-faint"}`}>
                      {m.available ? m.value || "—" : "未采集"}
                    </div>
                    <p className="text-sm leading-relaxed text-muted">{m.detail}</p>
                  </div>
                ))}
              </div>
            </section>
          );
        })}
      {data && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="space-y-3">
            <CardTitle>最近 Agent 运行</CardTitle>
            {!data.agent_runs.length && <p className="text-sm text-muted">还没有运行记录。</p>}
            {data.agent_runs.map((r) => (
              <div key={r.id} className="border-t border-line pt-2 text-sm">
                <div className="text-ink">{r.goal_title}</div>
                <div className="text-muted">
                  {r.agent_name}，{statusLabel(r.status)}，{r.steps} 步
                  {r.at ? `，${new Date(r.at).toLocaleString()}` : ""}
                </div>
                {r.error && <div className="text-xs text-amber">{r.error}</div>}
              </div>
            ))}
          </Card>
          <Card className="space-y-3">
            <CardTitle>最近工具调用</CardTitle>
            {!data.tool_uses.length && <p className="text-sm text-muted">还没有工具调用。</p>}
            {data.tool_uses.map((t) => (
              <div key={t.id} className="border-t border-line pt-2 text-sm">
                <div className="text-ink">{zhToolName(t.tool_name)}</div>
                <div className="text-muted">
                  {t.goal_title}，{t.status === "ok" ? "成功" : "失败"}
                  {typeof t.duration_ms === "number" ? `，${t.duration_ms} ms` : ""}
                  {t.at ? `，${new Date(t.at).toLocaleString()}` : ""}
                </div>
              </div>
            ))}
          </Card>
        </div>
      )}
    </div>
  );
}
