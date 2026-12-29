"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, isActiveGoal, type Goal } from "@/lib/api";
import { tactileClass } from "@/components/BackLink";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { kindLabel, longGoalTitle } from "@/lib/formatContent";
import { kindTone } from "@/lib/kindTone";
import { statusLabel } from "@/lib/labels";
import { peekGoals, putGoals } from "@/lib/viewCache";

function TrashIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
      <path d="M3.5 4.5h9M6.2 4.4V3.2h3.6v1.2M4.5 4.5l.5 8.2h6l.5-8.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function DashboardPage() {
  const [goals, setGoals] = useState<Goal[]>(() => peekGoals() ?? []);
  const [loaded, setLoaded] = useState(() => peekGoals() !== null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const reload = () =>
    api
      .listGoals()
      .then((rows) => {
        putGoals(rows);
        setGoals(rows);
        setLoaded(true);
      })
      .catch((e) => setError(String(e.message || e)));

  useEffect(() => {
    void reload();
  }, []);

  const active = useMemo(() => goals.filter(isActiveGoal), [goals]);
  const done = useMemo(() => goals.filter((g) => !isActiveGoal(g)), [goals]);

  async function onDelete(g: Goal) {
    if (
      !confirm(
        `确定删除任务「${g.title}」？\n将一并删除子任务、出刊、对话、审批与工作区等全部相关记录，且不可恢复。`
      )
    )
      return;
    setBusyId(g.id);
    setError(null);
    try {
      await api.deleteGoal(g.id);
      await reload();
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusyId(null);
    }
  }

  function Row({ g }: { g: Goal }) {
    const running = g.status === "ACTIVE" || g.status === "RUNNING";
    const tone = kindTone(g.kind);
    const label = kindLabel(g.kind);
    const name = longGoalTitle(g);
    return (
      <div className="group relative cursor-pointer rounded-xl border border-[#E2DDD2] bg-[#FCFBF8] p-5 shadow-paper transition-all hover:border-[#C5BEB0] hover:bg-white">
        <Link href={`/goals/${g.id}`} prefetch className="absolute inset-0 rounded-xl" aria-label={name} />
        <div className="pointer-events-none flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <span
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg"
              style={{ background: tone.bg, color: tone.fg }}
            >
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                <rect x="2.5" y="2.5" width="11" height="11" rx="1.5" />
                <path d="M5 6h6M5 8.5h4" strokeLinecap="round" />
              </svg>
            </span>
            <div className="min-w-0 text-[15px] font-semibold text-ink">{name}</div>
          </div>
          {running ? (
            <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-[#E7F2EC] px-2 py-0.5 font-mono text-[11px] text-[#2F7D57]">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#2F7D57]" />
              {statusLabel(g.status)}
            </span>
          ) : (
            <span className="shrink-0 font-mono text-[11px] text-faint">{statusLabel(g.status)}</span>
          )}
        </div>
        <div className="relative mt-4 flex items-center justify-between border-t border-[#EFECE4] pt-3">
          <span className="pointer-events-none font-mono text-[11px] text-faint">{label}</span>
          <div className="flex items-center gap-1">
            <Link href={`/goals/${g.id}`} prefetch className={`${tactileClass} relative z-10 h-8`}>
              打开
              <span className="transition-transform group-hover:translate-x-0.5" aria-hidden>
                →
              </span>
            </Link>
            <button
              type="button"
              title="删除"
              aria-label="删除任务"
              disabled={busyId === g.id}
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                void onDelete(g);
              }}
              className="relative z-10 rounded-md p-1.5 text-faint opacity-0 transition hover:bg-[#F8E8E6] hover:text-danger group-hover:opacity-100 disabled:opacity-40"
            >
              <TrashIcon />
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <section className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-5">
        <div>
          <h1 className="page-title">工作台</h1>
          <p className="page-lead">进行中与已完成的任务。周期结果在收件箱查看。</p>
        </div>
        <Link href="/create" prefetch className={buttonVariants()}>
          + 创建任务
        </Link>
      </section>

      {error && <Card className="border-amber/40 text-amber">{error}</Card>}

      <section>
        <div className="mb-3 flex items-center gap-2">
          <h2 className="text-sm font-medium text-ink">进行中</h2>
          <span className="rounded-full bg-[#EFEAE2] px-2 py-0.5 font-mono text-[11px] tabular-nums text-faint">
            {loaded ? active.length : "—"}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          {active.map((g) => (
            <Row key={g.id} g={g} />
          ))}
          {!active.length && (
            <p className="col-span-full px-4 py-6 text-sm text-muted">
              {loaded ? (
                <>
                  还没有进行中的任务。
                  <Link href="/create" className="ml-2 text-moss underline underline-offset-2">
                    创建任务
                  </Link>
                </>
              ) : (
                "正在打开工作台…"
              )}
            </p>
          )}
        </div>
      </section>

      <section>
        <div className="mb-3 flex items-center gap-2">
          <h2 className="text-sm font-medium text-ink">已完成</h2>
          <span className="rounded-full bg-[#EFEAE2] px-2 py-0.5 font-mono text-[11px] tabular-nums text-faint">
            {loaded ? done.length : "—"}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          {done.map((g) => (
            <Row key={g.id} g={g} />
          ))}
          {!done.length && (
            <p className="col-span-full flex items-center gap-2 rounded-xl border border-dashed border-[#D6D0C4] px-4 py-5 text-sm text-faint">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
                <circle cx="8" cy="8" r="5.25" />
                <path d="M5.5 8.2 7.1 9.8 10.6 6.4" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              还没有已完成的任务。
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
