"use client";

import { useEffect, useState } from "react";
import { RefreshCw, Search, ChevronRight } from "lucide-react";
import { api } from "@/lib/api";

type Report = Awaited<ReturnType<typeof api.observe>>;
type Trace = Report["requests"][number];
const panel = "rounded-2xl border border-[#e6e6e8] bg-white p-5";
const muted = "text-xs text-[#656b70]";
const states = [
  { label: "已完成", color: "#238261" },
  { label: "等待确认", color: "#7594ce" },
  { label: "异常", color: "#cb694e" },
  { label: "处理中", color: "#a49bc9" },
  { label: "已停止", color: "#969ba1" },
  { label: "部分完成", color: "#b58229" },
];
const valid = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0;
const time = (n: number) => n < 1 ? "<1 ms" : n < 1000 ? Math.round(n) + " ms" : (n / 1000).toFixed(1) + " s";
const width = (v: number, max = 1) => Math.min(100, v * 100 / Math.max(max, 0.001)) + "%";
function status(s: string) {
  switch (s.toLowerCase()) {
    case "ok": case "succeeded": case "success": return 0;
    case "waiting": case "waiting_user": case "waiting_approval": return 1;
    case "limited": return 5;
    case "blocked": return 2;
    case "cancelled": case "paused": return 4;
    case "invalid": case "failed": case "error": return 2;
    default: return 3;
  }
}

function Activity({ rows }: { rows: Trace[] }) {
  const groups = new Map<string, number[]>();
  const counts = states.map(() => 0);
  for (const row of rows) {
    const values = groups.get(row.goal) || states.map(() => 0);
    values[status(row.status)]++;
    counts[status(row.status)]++;
    groups.set(row.goal, values);
  }
  const total = (values: number[]) => values.reduce((a,b) => a+b,0);
  const ordered = Array.from(groups).sort((a,b) => total(b[1]) - total(a[1]));
  let angle = 0;
  const stops = counts.map((n,i) => {
    const start = angle;
    angle += n * 360 / rows.length;
    return states[i].color + " " + start + "deg " + angle + "deg";
  });
  return <section className={panel}>
    <h2 className="font-semibold">请求分布</h2>
    <div className="mt-5 flex flex-wrap items-center gap-6">
      <div className="grid h-28 w-28 place-items-center rounded-full" style={{background: "conic-gradient(" + stops.join(",") + ")"}}>
        <div className="grid h-[86px] w-[86px] place-content-center rounded-full bg-white text-center">
          <strong className="text-2xl font-semibold">{rows.length}</strong><span className={muted}>次请求</span>
        </div>
      </div>
      <div className="min-w-32 flex-1 space-y-3">{states.map(({label,color},i) => counts[i] > 0 &&
        <div key={label} className="flex items-center gap-2 text-sm">
          <span className="h-2 w-2 rounded-full" style={{background:color}}/>{label}
          <b className="ml-auto font-medium">{counts[i]}</b>
          <span className={muted + " w-10 text-right"}>{Math.round(counts[i]*100/rows.length)}%</span>
        </div>)}</div>
    </div>
    <div className="mt-5 max-h-48 space-y-4 overflow-auto border-t pt-4">
      {ordered.map(([goal,values]) => <div key={goal}>
        <div className="mb-2 flex items-center gap-3 text-xs"><span className="truncate" title={goal}>{goal}</span><span className="ml-auto">{total(values)}</span></div>
        <div className="flex h-2 overflow-hidden rounded-full bg-[#f0f1f3]">{values.map((n,i) => n > 0 &&
          <div key={i} title={states[i].label + " " + n} style={{width:width(n,total(ordered[0][1])),background:states[i].color}}/>)}</div>
      </div>)}
    </div>
  </section>;
}

function Latency({ rows }: { rows: Trace[] }) {
  const samples = rows.filter(r => valid(r.duration_ms) && [0,2,5].includes(status(r.status))).slice(0,8);
  const max = Math.max(...samples.map(r => r.duration_ms!));
  const first = samples.map(r => r.ttft).filter(valid);
  const progress = samples.map(r => r.first_activity_ms).filter(valid);
  if (!samples.length) return null;
  return <section className={panel}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold">响应耗时</h2>
      <span className={muted}>最近 {samples.length} 次执行</span>
    </div>
    <div className="mt-5 flex flex-wrap gap-x-8 gap-y-2 border-b pb-4">
      {progress.length > 0 && <div><p className={muted}><span className="mr-2 inline-block h-2 w-2 rounded-full bg-[#238261]"/>平均首次进度</p>
        <p className="mt-1 text-xl font-semibold">{time(progress.reduce((a,b) => a+b,0)/progress.length)}</p></div>}
      {first.length > 0 && <div><p className={muted}><span className="mr-2 inline-block h-2 w-2 rounded-full bg-[#456ba9]"/>平均首 Token 延迟</p>
        <p className="mt-1 text-xl font-semibold">{time(first.reduce((a,b) => a+b,0)/first.length)}</p></div>}
      <div><p className={muted}><span className="mr-2 inline-block h-2 w-2 rounded-full bg-[#b4c8e8]"/>平均总耗时</p>
        <p className="mt-1 text-xl font-semibold">{time(samples.reduce((a,b) => a+b.duration_ms!,0)/samples.length)}</p></div>
    </div>
    <div className="mt-5 max-h-56 space-y-5 overflow-auto">
      {samples.map(r => <div key={r.trace_id} title={r.trace_id}>
        <div className="mb-2 flex gap-3 text-xs"><span className="truncate">{r.goal}</span>
          <span className="ml-auto shrink-0">{valid(r.ttft) && <span className="text-[#456ba9]">{time(r.ttft)} / </span>}{time(r.duration_ms!)}</span></div>
        <div className="relative h-2 rounded-full bg-[#f0f1f3]">
          {valid(r.first_activity_ms) && <span title={"首次进度 " + time(r.first_activity_ms)}
            className="absolute -top-0.5 h-3 w-0.5 rounded bg-[#238261]" style={{left:width(r.first_activity_ms,max)}}/>}
          <div className="h-full rounded-full bg-[#b4c8e8]" style={{width:width(r.duration_ms!,max)}}>
          {valid(r.ttft) && <div className="h-full rounded-full bg-[#456ba9]" style={{width:width(r.ttft,r.duration_ms)}}/>}
        </div></div>
      </div>)}
    </div>
  </section>;
}

function Quality({ metrics }: { metrics: Report["quality"] }) {
  const scores = metrics.filter(m => m.key !== "ttft" && m.n > 0 && valid(m.value) && m.value <= 1);
  if (!scores.length) return null;
  const colors = ["#238261", "#456ba9", "#7966ad"];
  return <section className={panel}>
    <h2 className="font-semibold">执行质量</h2>
    <div className="mt-5 grid gap-7 [grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr))]">
      {["RAG 检索","RAG 生成","Agent"].map((group,i) => {
        const subset = scores.filter(q => q.group === group);
        if (!subset.length) return null;
        return <div key={group}>
          <h3 className="mb-4 text-sm font-semibold" style={{color:colors[i]}}>{group}</h3>
          <div className="space-y-4">{subset.map(q => <div key={q.key} title={q.detail}>
            <div className="mb-1.5 flex items-baseline gap-2 text-sm">
              {q.label}<span className={muted}>n={q.n}</span>
              <strong className="ml-auto font-medium">{q.key === "mrr" ? q.value!.toFixed(3) : (100*q.value!).toFixed(q.key === "cpu" ? 2 : 1) + "%"}</strong>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-[#f0f1f3]"><div className="h-full rounded-full" style={{background:colors[i],width:width(q.value!)}}/></div>
          </div>)}</div>
        </div>;
      })}
    </div>
    {scores.some(q => q.group.startsWith("RAG")) && <p className={muted + " mt-5 border-t pt-3"}>RAG 由模型异步评估，召回率基于本次候选池。悬停可查看指标口径。</p>}
  </section>;
}

function TraceList({ rows }: { rows: Trace[] }) {
  const [filter,setFilter] = useState("");
  useEffect(() => {
    const trace = new URLSearchParams(window.location.search).get("trace");
    if (trace) {
      setFilter(trace);
      document.getElementById("trace-list")?.scrollIntoView();
    }
  }, []);
  const matches = rows.filter(r => (r.goal + " " + r.trace_id).toLowerCase().includes(filter.trim().toLowerCase()));
  return <section id="trace-list" className={panel}>
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h2 className="font-semibold">请求链路</h2>
      <label className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"><Search size={15} color="#777"/>
        <input aria-label="查找任务或 Trace ID" className="min-w-0 bg-transparent outline-none" placeholder="查找任务或 Trace ID" value={filter} onChange={e=>setFilter(e.target.value)}/>
      </label>
    </div>
    {!matches.length && <p className={muted}>没有匹配的请求</p>}
    {matches.map(r => {
      const state = states[status(r.status)];
      const date = new Date(r.at);
      return <details key={r.trace_id} className="group border-t border-[#ededee] text-sm">
        <summary className="flex cursor-pointer list-none flex-wrap items-center gap-3 py-3">
          <ChevronRight size={14} className="text-neutral-400 group-open:rotate-90"/>
          <span className="min-w-24 flex-1 truncate">{r.goal}</span>
          <code className="hidden text-xs text-neutral-500 md:block">{r.trace_id.slice(0,10)}</code>
          <span className="flex min-w-20 items-center gap-2 text-xs"><span className="h-2 w-2 rounded-full" style={{background:state.color}}/>{state.label}</span>
          {valid(r.duration_ms) && <span className="w-16 text-right text-xs">{time(r.duration_ms)}</span>}
        </summary>
        <div className="mb-3 space-y-3 rounded-lg bg-[#f7f8fa] p-4 text-xs">
          <div className="flex flex-wrap gap-3 text-neutral-600"><code className="break-all">Trace ID · {r.trace_id}</code>
            {Number.isFinite(date.getTime()) && date.toLocaleString()}
            {r.code && <code style={{color:state.color}}>{r.code}</code>}
            {valid(r.first_activity_ms) && <span>首次进度 {time(r.first_activity_ms)}</span>}
            {valid(r.ttft) && <span>首段正文 {time(r.ttft)}</span>}
            {valid(r.pool) && valid(r.k) && <span>Top {r.k} / {r.pool}</span>}
          </div>
          {r.stages.map((s,i) => <div key={i} className="flex items-center gap-3">
            <span className="w-28">{s.name}</span>
            {valid(s.ms) && <><div className="h-1 flex-1 rounded bg-[#e6e9ed]"><div className="h-full rounded bg-[#7594ce]" style={{width:width(s.ms,r.duration_ms || s.ms)}}/></div>
              <span className="w-20 text-right">+{time(s.ms)}</span></>}
          </div>)}
        </div>
      </details>;
    })}
  </section>;
}

export default function ObservePage() {
  const [data,setData] = useState<Report>();
  const [busy,setBusy] = useState(true);
  const [error,setError] = useState(false);
  async function refresh() {
    setBusy(true);
    setError(false);
    try { setData(await api.observe()); }
    catch { setError(true); }
    finally { setBusy(false); }
  }
  useEffect(() => { void refresh(); }, []);
  const rows = data?.requests || [];
  return <div className="mx-auto max-w-5xl space-y-5 pb-8 tabular-nums text-ink">
    <div className="flex items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold">观测</h1>
      <button type="button" disabled={busy} className="flex items-center gap-2 rounded-lg border bg-white px-3 py-2 text-sm hover:bg-neutral-50" onClick={refresh}>
        <RefreshCw size={14} className={busy ? "animate-spin" : ""}/>刷新</button>
    </div>
    {error && <p role="alert">加载失败，请刷新重试。</p>}
    {data && (rows.length > 0 || data.quality.some(q=>q.n > 0 && valid(q.value))) ? <>
      {rows.length > 0 && <div className={"grid gap-5 " + (rows.some(r => valid(r.duration_ms) && [0,2,5].includes(status(r.status))) ? "lg:grid-cols-2" : "")}>
        <Activity rows={rows}/><Latency rows={rows}/>
      </div>}
      <Quality metrics={data.quality}/>
      {rows.length > 0 && <TraceList rows={rows}/>}
    </> : !error && <p className={panel + " text-sm text-neutral-500"}>{busy ? "正在加载请求…" : "完成首次对话后即可查看请求分布与耗时。"}</p>}
  </div>;
}
