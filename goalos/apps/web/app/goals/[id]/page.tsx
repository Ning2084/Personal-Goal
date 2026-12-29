"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { clsx } from "clsx";
import { ApiError, api, type Goal } from "@/lib/api";
import { BackLink, tactileClass } from "@/components/BackLink";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { GoalChat } from "@/components/GoalChat";
import { kindLabel, longGoalTitle } from "@/lib/formatContent";
import { statusLabel } from "@/lib/labels";

/** 与后端 PRODUCE_JOB_STALE_SECONDS 对齐：超时 running 不当作仍在生成 */
const PRODUCE_STALE_MS = 30 * 60 * 1000;

function isProduceJobRunning(job?: { status?: string; started_at?: string } | null): boolean {
  if (job?.status !== "running") return false;
  if (!job.started_at) return true;
  const t = Date.parse(job.started_at);
  if (Number.isNaN(t)) return true;
  return Date.now() - t <= PRODUCE_STALE_MS;
}

type StudyWeek = {
  index: number;
  title?: string;
  deliverable?: string;
  requirements?: string[];
  acceptance?: string;
  sources?: string[];
  status?: string;
  note?: string;
  started_on?: string;
  due_on?: string;
  day_done?: string[];
};

function localToday(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function WeeklyPlan({
  goal,
  open,
  note,
  busy,
  onNote,
  onReview,
  onToday,
}: {
  goal: Goal;
  open: boolean;
  note: string;
  busy: boolean;
  onNote: (value: string) => void;
  onReview: (week: number, passed: boolean) => void;
  onToday: () => void;
}) {
  const study = (goal.life_config?.study || {}) as { current_week?: number; weeks?: StudyWeek[] };
  const weeks = Array.isArray(study.weeks) ? study.weeks : [];
  const current = Number(study.current_week || 1);
  const today = localToday();
  if (!open) return null;
  return (
    <div className="space-y-3">
      <Card>
          <CardTitle>任务清单</CardTitle>
          <p className="mt-1 text-sm text-muted">这是生成方案时排出的每周要求。每天可以提交完成，每一周单独验收。未完成会把这一周和后面的时间顺延。</p>
          {!weeks.length && <p className="mt-3 text-sm text-muted">还没有任务清单。先点「生成方案」，这里会列出每周要完成的要求。</p>}
          <div className="mt-4 space-y-3">
            {weeks.map((week) => {
              const passed = week.status === "passed";
              const active = week.index === current && !passed;
              const doneToday = (week.day_done || []).includes(today);
              const requirements = (week.requirements || []).filter(Boolean);
              const sources = (week.sources || []).filter((url) => /^https?:\/\//.test(url));
              return (
                <div key={week.index} className="rounded-lg border border-[#E2DDD2] bg-white px-3 py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-ink">
                        第{week.index}周 {week.title}
                      </div>
                      <div className="mt-0.5 text-xs text-muted">
                        {week.started_on ? `${week.started_on} 至 ${week.due_on || "待定"}` : "等上一周通过后开始"}
                      </div>
                    </div>
                    <span className="font-mono text-[11px] text-faint">{passed ? "已验收" : active ? "进行中" : "未开始"}</span>
                  </div>
                  {requirements.length > 0 && (
                    <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-ink/85">
                      {requirements.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  )}
                  {(week.acceptance || week.deliverable) && (
                    <p className="mt-2 text-xs text-muted">验收标准：{week.acceptance || week.deliverable}</p>
                  )}
                  {sources.length > 0 && (
                    <p className="mt-1 text-xs text-muted">
                      参考：
                      {sources.map((url) => (
                        <a key={url} href={url} target="_blank" rel="noreferrer" className="ml-2 underline">
                          {url.replace(/^https?:\/\//, "").slice(0, 42)}
                        </a>
                      ))}
                    </p>
                  )}
                  {week.note ? <p className="mt-2 text-xs text-muted">说明：{week.note}</p> : null}
                  {active && (
                    <div className="mt-3 space-y-2">
                      <Button size="sm" variant="outline" disabled={busy || doneToday} onClick={onToday}>
                        {doneToday ? "今日已提交" : "提交今日完成"}
                      </Button>
                      <textarea
                        className="field min-h-16 w-full p-3 text-sm"
                        placeholder="验收说明，可选"
                        value={note}
                        onChange={(e) => onNote(e.target.value)}
                      />
                      <div className="flex flex-wrap gap-2">
                        <Button size="sm" disabled={busy} onClick={() => onReview(week.index, true)}>
                          验收：完成
                        </Button>
                        <Button size="sm" variant="outline" disabled={busy} onClick={() => onReview(week.index, false)}>
                          验收：未完成
                        </Button>
                      </div>
                    </div>
                  )}
                  {!active && (
                    <div className="mt-3">
                      <Button size="sm" variant="outline" disabled>
                        {passed ? "本周已验收" : "等待上一周验收"}
                      </Button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </Card>
    </div>
  );
}

export default function GoalDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [showWeeks, setShowWeeks] = useState(false);

  const reload = async () => {
    if (!params.id) return;
    try {
      const g = await api.getGoal(params.id);
      setGoal(g);
      const init: Record<string, string> = {};
      for (const q of g.clarifying_questions || []) init[q] = answers[q] || "";
      setAnswers(init);
    } catch {
      setGoal(null);
    }
  };

  useEffect(() => {
    void reload();
    const t = setInterval(() => void reload(), 5000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.id]);

  if (!goal) return <Card>正在加载…</Card>;

  const questions = goal.clarifying_questions || [];
  const needsAnswer = goal.status === "WAITING_USER" && questions.length > 0;
  const produceRunning = isProduceJobRunning(
    goal.life_config?.produce_job as { status?: string; started_at?: string } | undefined
  );
  const waitingApproval = goal.status === "WAITING_APPROVAL";
  const isActive = goal.status === "ACTIVE";
  const isPaused = goal.status === "PAUSED";
  const started = isActive || goal.status === "RUNNING";
  const produceLocked = !started;
  const produceDisabled = busy || produceRunning || produceLocked;
  const produceClass = produceLocked
    ? "cursor-default border border-[#DDD8CC] bg-[#EFECE4] text-faint shadow-none hover:bg-[#EFECE4] active:translate-y-0 disabled:opacity-100"
    : undefined;
  const startDisabled = busy || needsAnswer || waitingApproval || isActive;
  const pauseDisabled = busy || !isActive || waitingApproval;
  const kindZh = kindLabel(goal.kind);
  const displayTitle = longGoalTitle(goal);
  const occasion = goal.kind === "trip_plan" || goal.kind === "dining_reco";
  const plan = (goal.life_config?.plan || {}) as { body?: string; unread?: boolean };
  const hasPlan = Boolean((plan.body || "").trim());
  const planUnread = hasPlan && plan.unread === true;
  const listLabel = goal.kind === "dining_reco" ? "推荐清单" : "旅游清单";

  async function run(action: "start" | "pause" | "resume") {
    setMessage(null);
    setBusy(true);
    try {
      if (action === "start") {
        await api.startGoal(goal!.id);
      } else if (action === "pause") {
        await api.pauseGoal(goal!.id);
      } else {
        await api.resumeGoal(goal!.id);
      }
      setMessage(null);
      await reload();
    } catch (e) {
      const err = e as ApiError;
      setMessage(err.message || String(e));
      await reload();
    } finally {
      setBusy(false);
    }
  }

  async function submitAnswers() {
    setBusy(true);
    setMessage(null);
    try {
      const filled = Object.fromEntries(Object.entries(answers).filter(([, v]) => v.trim()));
      await api.answerGoal(goal!.id, { answers: filled, note: note.trim() || undefined });
      setNote("");
      setMessage("补充信息已保存。");
      await reload();
    } catch (e) {
      setMessage(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  async function produce() {
    if (goal!.status !== "ACTIVE" && goal!.status !== "RUNNING") return;
    setBusy(true);
    setMessage(null);
    try {
      await api.produceGoalResult(goal!.id, "manual");
      await reload();
    } catch (e) {
      setMessage(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  }

  async function onDelete() {
    if (
      !confirm(
        `确定删除任务「${goal!.title}」？\n将一并删除子任务、出刊、对话、审批与工作区等全部相关记录，且不可恢复。`
      )
    )
      return;
    setBusy(true);
    try {
      await api.deleteGoal(goal!.id);
      router.replace("/");
    } catch (e) {
      setMessage(String((e as Error).message || e));
      setBusy(false);
    }
  }

  const running = goal.status === "ACTIVE" || goal.status === "RUNNING";

  return (
    <div className="flex w-full flex-col gap-4">
      <div className="mb-0 flex flex-wrap items-center justify-between gap-3">
        <BackLink href="/">返回工作台</BackLink>
        <div className="flex flex-wrap items-center gap-2">
          {occasion ? (
            <>
              <Button
                size="sm"
                className={produceClass}
                disabled={produceDisabled}
                title={produceLocked ? "请先启动任务" : undefined}
                onClick={() => void produce()}
              >
                {produceRunning ? "生成中…" : "重新生成"}
              </Button>
              <Link
                href={hasPlan ? `/goals/${goal.id}/plan` : `/goals/${goal.id}`}
                aria-disabled={!hasPlan}
                onClick={(e) => {
                  if (!hasPlan) e.preventDefault();
                }}
                className={clsx(tactileClass, "relative", !hasPlan && "pointer-events-none opacity-50")}
              >
                {listLabel}
                {planUnread ? <span className="absolute -right-1 -top-1 h-1.5 w-1.5 bg-amber" aria-label="未读" /> : null}
              </Link>
            </>
          ) : (
            <Button
              size="sm"
              className={produceClass}
              disabled={produceDisabled}
              title={produceLocked ? "请先启动任务" : undefined}
              onClick={() => void produce()}
            >
              {produceRunning ? "生成中…" : "生成方案"}
            </Button>
          )}
          <div className="inline-flex rounded-md border border-[#DDD8CC] bg-[#EFECE4] p-0.5">
            <Button
              size="sm"
              variant="outline"
              disabled={startDisabled}
              className={`h-7 border-0 shadow-none ${startDisabled ? "bg-transparent text-faint" : "bg-white text-ink"}`}
              onClick={() => void run(isPaused ? "resume" : "start")}
            >
              {isPaused ? "继续" : "启动"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={pauseDisabled}
              className={`h-7 border-0 shadow-none ${pauseDisabled ? "bg-transparent text-faint" : "bg-white text-ink"}`}
              onClick={() => void run("pause")}
            >
              暂停
            </Button>
          </div>
          {goal.kind === "learn_tech" && (
            <button type="button" className={tactileClass} onClick={() => setShowWeeks((v) => !v)}>
              {showWeeks ? "收起任务清单" : "任务清单"}
            </button>
          )}
          <Link href={`/goals/${goal.id}/edit`} prefetch className={tactileClass}>
            任务编辑
          </Link>
          <span className="mx-1 hidden h-5 w-px bg-line sm:inline-block" />
          <button
            type="button"
            title="删除任务"
            aria-label="删除任务"
            disabled={busy}
            onClick={() => void onDelete()}
            className="rounded-md p-1.5 text-faint transition hover:bg-[#F8E8E6] hover:text-danger disabled:opacity-40"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <path d="M3.5 4.5h9M6.2 4.4V3.2h3.6v1.2M4.5 4.5l.5 8.2h6l.5-8.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
          </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E2DDD2] bg-[#FCFBF8] px-6 py-4 shadow-[0_1px_0_rgba(28,25,23,0.06)]">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h1 className="text-[20px] font-semibold tracking-tight text-ink">{displayTitle}</h1>
          {goal.status !== "DRAFT" ? (
            <span
              className={clsx(
                "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-mono text-[11px] tabular-nums",
                running ? "bg-[#E7F2EC] text-[#2F7D57]" : "bg-[#EFEAE2] text-muted"
              )}
            >
              {running ? <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#2F7D57]" /> : null}
              {statusLabel(goal.status)}
            </span>
          ) : null}
          {kindZh && kindZh !== goal.title ? (
            <span className="rounded-full bg-[#EFEAE2] px-2 py-0.5 font-mono text-[11px] text-muted">{kindZh}</span>
          ) : null}
        </div>
        {goal.created_at ? (
          <p className="font-mono text-[11px] tabular-nums text-faint">创建于 {new Date(goal.created_at).toLocaleString()}</p>
        ) : null}
      </div>
      {goal.kind === "learn_tech" && (
        <WeeklyPlan
          goal={goal}
          open={showWeeks}
          note={note}
          busy={busy}
          onNote={setNote}
          onReview={(week, passed) => {
            setBusy(true);
            void api
              .studyReview(goal.id, passed, note, week)
              .then((g) => {
                setGoal(g);
                setMessage(passed ? "本周已通过，下一周从今天开始。" : "本周未完成，后续时间已顺延一周。");
              })
              .catch((e) => setMessage(String((e as Error).message || e)))
              .finally(() => setBusy(false));
          }}
          onToday={() => {
            setBusy(true);
            void api
              .studyDay(goal.id)
              .then((g) => {
                setGoal(g);
                setMessage("已记下今天完成。");
              })
              .catch((e) => setMessage(String((e as Error).message || e)))
              .finally(() => setBusy(false));
          }}
        />
      )}
      {waitingApproval && (
        <p className="text-sm text-amber">有操作正在等待你在收件箱确认，确认前暂不能启动或暂停。</p>
      )}
      {message && <p className="text-sm text-ink/80">{message}</p>}

      {needsAnswer && (
        <Card>
          <CardTitle>需要你补充几项信息</CardTitle>
          <p className="mt-1 text-xs text-muted">补全后即可启动本任务。</p>
          <div className="mt-4 space-y-4">
            {questions.map((q) => (
              <label key={q} className="block space-y-1">
                <span className="text-sm text-ink/80">{q}</span>
                <textarea
                  className="field min-h-16 w-full p-3"
                  value={answers[q] || ""}
                  onChange={(e) => setAnswers((prev) => ({ ...prev, [q]: e.target.value }))}
                />
              </label>
            ))}
            <label className="block space-y-1">
              <span className="text-sm text-ink/80">其他补充（可选）</span>
              <textarea
                className="field min-h-16 w-full p-3"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </label>
            <Button disabled={busy} onClick={() => void submitAnswers()}>
              保存
            </Button>
          </div>
        </Card>
      )}

      <GoalChat goalId={goal.id} goalKind={goal.kind} />
    </div>
  );
}
