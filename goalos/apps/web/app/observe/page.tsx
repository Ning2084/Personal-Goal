"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";

type Metric = { group: string; label: string; available: boolean; value: string | null; detail: string };

const RETRIEVAL = ["Top-K 命中率", "召回率", "精确率", "平均倒数排名（MRR）"];
const GENERATION = ["忠实度", "答案相关性", "上下文准确度"];

function parseUnit(value: string | null, available: boolean): number | null {
  if (!available || !value || value === "未采集") return null;
  const pct = value.match(/([\d.]+)\s*%/);
  if (pct) return Math.max(0, Math.min(1, Number(pct[1]) / 100));
  const num = value.match(/[\d.]+/);
  if (!num) return null;
  const n = Number(num[0]);
  if (Number.isNaN(n)) return null;
  if (n > 1 && n <= 100) return n / 100;
  if (n >= 0 && n <= 1) return n;
  return null;
}

function lookup(metrics: Metric[], label: string, aliases: string[] = []) {
  return metrics.find((m) => m.label === label || aliases.includes(m.label));
}

type Point = { t: string; v: number };
type Series = { name: string; source: string; points: Point[] };

export default function ObservePage() {
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [runs, setRuns] = useState<Array<{ id: string; status: string }>>([]);
  const [series, setSeries] = useState<Series[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .observe()
      .then((d) => {
        setMetrics(d.metrics);
        setRuns(d.agent_runs.slice(0, 16));
        const fromApi = d.series || [];
        if (fromApi.length) {
          setSeries(fromApi);
        } else {
          const latency = d.tool_uses
            .filter((row) => row.at && typeof row.duration_ms === "number")
            .map((row) => ({ t: row.at as string, v: row.duration_ms as number }))
            .reverse();
          const steps = d.agent_runs
            .filter((row) => row.at)
            .map((row) => ({ t: row.at as string, v: row.steps }))
            .reverse();
          const next: Series[] = [];
          if (latency.length) next.push({ name: "工具延迟", source: "local", points: latency });
          if (steps.length) next.push({ name: "运行步数", source: "local", points: steps });
          setSeries(next);
        }
        setError(null);
      })
      .catch((e) => setError(String((e as Error).message || e)));
  }, []);

  const retrieval = useMemo(
    () => RETRIEVAL.map((label) => ({ label, ratio: parseUnit(lookup(metrics, label)?.value ?? null, Boolean(lookup(metrics, label)?.available)) })),
    [metrics]
  );
  const generation = useMemo(
    () =>
      GENERATION.map((label) => ({
        label,
        ratio: parseUnit(lookup(metrics, label)?.value ?? null, Boolean(lookup(metrics, label)?.available)),
      })),
    [metrics]
  );
  const toolAcc = lookup(metrics, "工具调用准确率", ["工具选择准确率"]);
  const taskOk = lookup(metrics, "任务执行成功率", ["Task 成功率", "Goal 完成率"]);
  const ttft = lookup(metrics, "首 Token 延迟（TTFT）", ["工具平均延迟"]);
  const util = lookup(metrics, "资源利用率", ["Sandbox 资源使用量"]);

  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <h1 className="text-2xl font-semibold text-ink">观测</h1>
      {error && <p className="text-sm text-amber">{error}</p>}
      <IsolatedLines series={series} />
      <section aria-label="检索">
        <h2 className="mb-3 text-sm text-ink">检索</h2>
        <div className="space-y-3">
          {retrieval.map((row) => (
            <div key={row.label} className="grid grid-cols-[9rem_minmax(0,1fr)_4rem] items-center gap-3">
              <span className="text-sm text-ink">{row.label}</span>
              <svg viewBox="0 0 240 16" className="h-4 w-full" role="img" aria-label={row.label}>
                <line x1="4" y1="8" x2="236" y2="8" stroke="#E6E6E8" strokeWidth="2" />
                <circle
                  cx={row.ratio == null ? 4 : 4 + row.ratio * 232}
                  cy="8"
                  r="5"
                  fill={row.ratio == null ? "none" : "#1C1C1C"}
                  stroke="#1C1C1C"
                />
              </svg>
              <span className="text-right font-mono text-xs tabular-nums text-[#666259]">
                {row.ratio == null ? "未采集" : row.ratio.toFixed(2)}
              </span>
            </div>
          ))}
        </div>
      </section>
      <section aria-label="生成">
        <h2 className="mb-3 text-sm text-ink">生成</h2>
        <Triangle rows={generation} />
      </section>
      <section aria-label="Agent" className="space-y-4">
        <h2 className="text-sm text-ink">Agent</h2>
        <PairBar label="工具调用准确率" ratio={parseUnit(toolAcc?.value ?? null, Boolean(toolAcc?.available))} />
        <PairBar label="任务执行成功率" ratio={parseUnit(taskOk?.value ?? null, Boolean(taskOk?.available))} />
        <div>
          <div className="mb-1 flex justify-between text-sm text-ink">
            <span>首 Token 延迟（TTFT）</span>
            <span className="font-mono text-xs tabular-nums text-[#666259]">{ttft?.available ? ttft.value : "未采集"}</span>
          </div>
          <svg viewBox="0 0 240 36" className="h-9 w-full" role="img" aria-label="首 Token 延迟">
            <polyline
              fill="none"
              stroke={ttft?.available ? "#1C1C1C" : "#D4D4D6"}
              strokeDasharray={ttft?.available ? undefined : "4 4"}
              strokeWidth="2"
              points={ttft?.available ? "0,28 40,22 80,24 120,14 160,18 200,8 240,12" : "0,18 240,18"}
            />
          </svg>
        </div>
        <div>
          <div className="mb-1 flex justify-between text-sm text-ink">
            <span>资源利用率</span>
            <span className="font-mono text-xs tabular-nums text-[#666259]">{util?.available ? util.value : "未采集"}</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-[#ECECEE]">
            <div
              className="h-full bg-[#1C1C1C]"
              style={{ width: `${(parseUnit(util?.value ?? null, Boolean(util?.available)) ?? 0) * 100}%` }}
            />
          </div>
        </div>
        <div className="flex items-center gap-1.5" aria-label="最近运行">
          {runs.length === 0 && <span className="text-xs text-[#969084]">未采集</span>}
          {runs.map((run) => (
            <span
              key={run.id}
              className={`h-2.5 w-2.5 rounded-full ${run.status === "FAILED" || run.status === "failed" ? "bg-[#D4552B]" : "bg-[#1C1C1C]"}`}
              title={run.status}
            />
          ))}
        </div>
      </section>
    </div>
  );
}

const LINE_COLORS = ["#1C1C1C", "#1F7A4D", "#D4552B"];

function IsolatedLines({ series }: { series: Series[] }) {
  const width = 640;
  const height = 220;
  const pad = 16;
  const drawn = series
    .map((item, index) => {
      const values = item.points.map((point) => point.v).filter((value) => Number.isFinite(value));
      if (values.length < 1) return null;
      const min = Math.min(...values);
      const max = Math.max(...values);
      const span = max - min || 1;
      const step = values.length === 1 ? 0 : (width - pad * 2) / (values.length - 1);
      const points = values
        .map((value, i) => {
          const x = pad + i * step;
          const y = height - pad - ((value - min) / span) * (height - pad * 2);
          return `${x},${y}`;
        })
        .join(" ");
      return { name: item.name, color: LINE_COLORS[index % LINE_COLORS.length], points };
    })
    .filter((item): item is { name: string; color: string; points: string } => Boolean(item));

  return (
    <section aria-label="趋势">
      <svg viewBox={`0 0 ${width} ${height}`} className="h-56 w-full" role="img">
        <line x1={pad} y1={height - pad} x2={width - pad} y2={height - pad} stroke="#E6E6E8" />
        <line x1={pad} y1={pad} x2={pad} y2={height - pad} stroke="#E6E6E8" />
        {drawn.map((line) => (
          <polyline key={line.name} points={line.points} fill="none" stroke={line.color} strokeWidth="1.6" />
        ))}
      </svg>
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-[#5C5C5C]">
        {drawn.length === 0 && <span>未采集</span>}
        {drawn.map((line) => (
          <span key={line.name} className="inline-flex items-center gap-1.5">
            <span className="inline-block h-px w-4" style={{ background: line.color, height: 2 }} />
            {line.name}
          </span>
        ))}
      </div>
    </section>
  );
}

function PairBar({ label, ratio }: { label: string; ratio: number | null }) {
  return (
    <div className="grid grid-cols-[9rem_minmax(0,1fr)_4rem] items-center gap-3">
      <span className="text-sm text-ink">{label}</span>
      <div className="h-2 rounded-full bg-[#ECECEE]">
        <div className="h-full rounded-full bg-[#1C1C1C]" style={{ width: `${(ratio ?? 0) * 100}%` }} />
      </div>
      <span className="text-right font-mono text-xs tabular-nums text-[#666259]">{ratio == null ? "未采集" : `${Math.round(ratio * 100)}%`}</span>
    </div>
  );
}

function Triangle({ rows }: { rows: Array<{ label: string; ratio: number | null }> }) {
  const cx = 120;
  const cy = 108;
  const r = 78;
  const angles = [-90, 30, 150].map((d) => (d * Math.PI) / 180);
  const point = (i: number, scale: number) => {
    const a = angles[i];
    return [cx + Math.cos(a) * r * scale, cy + Math.sin(a) * r * scale];
  };
  const outline = angles.map((_, i) => point(i, 1).join(",")).join(" ");
  const any = rows.some((row) => row.ratio != null);
  const shape = rows.map((row, i) => point(i, row.ratio ?? 0).join(",")).join(" ");
  return (
    <svg viewBox="0 0 240 220" className="mx-auto h-56 w-full max-w-sm" role="img" aria-label="生成质量">
      <polygon points={outline} fill="none" stroke="#E6E6E8" strokeDasharray={any ? undefined : "5 4"} />
      {any && <polygon points={shape} fill="rgba(28,28,28,0.08)" stroke="#1C1C1C" />}
      {rows.map((row, i) => {
        const [x, y] = point(i, 1);
        return (
          <text key={row.label} x={x} y={y + (i === 0 ? -8 : 14)} textAnchor="middle" fontSize="11" fill="#1F1E1A">
            {row.label}
            {row.ratio == null ? " · 未采集" : ` ${row.ratio.toFixed(2)}`}
          </text>
        );
      })}
    </svg>
  );
}
