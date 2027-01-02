"use client";

import { useEffect, useState } from "react";
import { Check, ChevronRight, CircleAlert, LoaderCircle, Search, Sparkles, Wrench } from "lucide-react";
import type { Step } from "@/lib/backgroundChat";

function duration(ms: number) {
  if (ms < 1) return "<1 ms";
  return ms < 1000 ? Math.round(ms) + " ms" : (ms / 1000).toFixed(1) + " 秒";
}

export function ExecutionTrail({ steps, running = false, failed = false }: {
  steps: Step[]; running?: boolean; failed?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const active = steps.filter(s => s.state === "running").at(-1);
  useEffect(() => {
    if (!running) return;
    const start = performance.now();
    setElapsed(0);
    const timer = setInterval(() => setElapsed(performance.now() - start), 1000);
    return () => clearInterval(timer);
  }, [running, active?.id]);
  if (!steps.length && !running) return null;
  const total = Math.max(0,...steps.map(step => step.ms + (step.duration_ms || 0)));
  const tools = steps.filter(s => ["tool","retriever"].includes(s.kind)).length;
  const limited = steps.some(s => s.state === "limited");
  const title = running ? active?.label || "正在处理请求" : failed ? "执行未完成" : limited ? "执行过程 · 来源不足" : "执行过程";
  return <div className="w-full min-w-0 text-[13px] text-[#61656b]">
    <button type="button" aria-expanded={open} onClick={() => setOpen(v => !v)}
      className="flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 rounded-md py-1 text-left hover:text-ink focus-visible:outline-[#368061]">
      {running ? <LoaderCircle size={15} className="motion-safe:animate-spin text-[#238261]"/> :
        failed || limited ? <CircleAlert size={15} className="text-amber"/> : <Sparkles size={14}/>}
      <span aria-live="polite">{title}</span>
      {!running && tools > 0 && <span className="text-xs">调用 {tools} 次工具</span>}
      {(!running || elapsed >= 1000) && <span className="tabular-nums text-xs text-[#75787d]">
        {duration(running ? (active?.ms ?? total) + elapsed : total)}</span>}
      <ChevronRight size={13} className={open ? "rotate-90" : ""}/>
    </button>
    {open && <ol className="my-2 ml-[7px] max-h-52 space-y-3 overflow-auto border-l border-[#e0e3e5] pl-4 pr-2">
      {steps.map(step => {
        const Icon = step.kind === "retriever" ? Search : step.kind === "generation" ? Sparkles : Wrench;
        return <li key={step.id} className="flex items-start gap-2">
          <Icon size={14} className="mt-0.5 shrink-0"/>
          <div className="min-w-0 flex-1">
            <span>{step.label.replace(/^正在/, "")}</span>
            {step.summary && <span className="ml-2 text-[#73777c]">{step.summary}</span>}
            <code className="mt-0.5 block break-all text-[11px] text-[#73777c]">{step.name}</code>
          </div>
          {step.duration_ms != null && <span className="text-xs tabular-nums">{duration(step.duration_ms)}</span>}
          {step.state === "done" ? <Check size={14} className="text-[#238261]"/> :
            running && step.state === "running" ? <LoaderCircle size={14} className="motion-safe:animate-spin"/> : <CircleAlert size={14} className="text-amber"/>}
        </li>;
      })}
    </ol>}
  </div>;
}
