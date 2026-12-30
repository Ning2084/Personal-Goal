"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { clsx } from "clsx";
import { ApiError, api, type Goal } from "@/lib/api";
import { BackLink, tactileClass } from "@/components/BackLink";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { GoalChat } from "@/components/GoalChat";
import { kindLabel, longGoalTitle } from "@/lib/formatContent";
import { sessionsOf } from "@/lib/project";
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
  requirements?: string[];
  acceptance?: string;
  status?: string;
  outcome?: string;
  started_on?: string;
  due_on?: string;
};

function weekStateLabel(week: StudyWeek): string {
  if (week.outcome === "early") return "提前完成";
  if (week.outcome === "late") return "超时完成";
  if (week.outcome === "done") return "完成";
  if (week.outcome === "missed") return "未完成";
  if (week.status === "passed") return "完成";
  return "";
}

function WeeklyPlan({
  goal,
  busy,
  onReview,
}: {
  goal: Goal;
  busy: boolean;
  onReview: (week: number) => void;
}) {
  const study = (goal.life_config?.study || {}) as { current_week?: number; weeks?: StudyWeek[] };
  const weeks = Array.isArray(study.weeks) ? study.weeks : [];
  const current = Number(study.current_week || 1);
  return (
    <section className="h-[calc(100vh-210px)] min-h-[540px] overflow-y-auto rounded-xl border border-[#E6E6E8] bg-[#FFFFFF] px-5 py-5 shadow-[0_1px_0_rgba(28,25,23,0.06)]">
      <h2 className="text-[15px] font-medium text-ink">任务清单</h2>
      <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
        每周一件要完成的事。只核对本周，可以提前。提前核对后，后面各周从提交当天重新排开。过了本周还没核对，结束日记到今天，状态是未完成。
      </p>
      {!weeks.length && (
        <p className="mt-4 text-sm text-muted">任务清单还在生成。稍后再打开；若一直没有，点「生成方案」重试。</p>
      )}
      {weeks.length > 0 && (
        <div className="mt-5 overflow-hidden rounded-lg border border-[#E6E6E8] bg-white">
          <div className="hidden grid-cols-[minmax(0,1.6fr)_11.5rem] bg-[#EFECE4] text-xs font-medium text-ink md:grid">
            <div className="px-3 py-2">每周要求</div>
            <div className="border-l border-[#E6E6E8] px-3 py-2">完成核对</div>
          </div>
          {weeks.map((week) => {
            const requirement = (week.requirements || []).find((item) => item.trim()) || week.acceptance || week.title || "";
            const steps = requirement
              .split(/[；;]/)
              .map((item) => item.trim())
              .filter(Boolean);
            const label = weekStateLabel(week);
            const canReview = week.index === current && week.status !== "passed";
            return (
              <div
                key={week.index}
                className="grid border-t border-[#E6E6E8] first:border-t-0 md:grid-cols-[minmax(0,1.6fr)_11.5rem] md:first:border-t"
              >
                <div className="px-3 py-3">
                  <div className="text-sm font-medium text-ink">
                    第{week.index}周 {week.title}
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] tabular-nums text-faint">
                    {week.started_on || "—"} 至 {week.due_on || "—"}
                  </div>
                  <div className="mt-2 space-y-1.5">
                    {(steps.length ? steps : [requirement]).map((step, index) => (
                      <p key={`${week.index}-${index}`} className="text-sm leading-relaxed text-ink/85">
                        {step}
                      </p>
                    ))}
                  </div>
                </div>
                <div className="flex flex-col items-start justify-center gap-2 border-t border-[#E6E6E8] px-3 py-3 md:border-l md:border-t-0">
                  <div className="text-xs font-medium text-ink md:hidden">完成核对</div>
                  {label ? (
                    <span
                      className={`font-mono text-[11px] tabular-nums ${label === "未完成" ? "text-[#D4552B]" : "text-[#1C1C1C]"}`}
                    >
                      {label}
                    </span>
                  ) : null}
                  <Button size="sm" variant={canReview ? "default" : "outline"} disabled={!canReview || busy} onClick={() => onReview(week.index)}>
                    核对完成
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default function GoalDetailPage() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showWeeks, setShowWeeks] = useState(false);

  const reload = async () => {
    if (!params.id) return;
    try {
      const g = await api.getGoal(params.id);
      setGoal(g);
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
  const studyWeeks = ((goal.life_config?.study || {}) as { weeks?: unknown[] }).weeks;
  const studyJob = (goal.life_config?.study_job || {}) as { status?: string };
  const checklistReady = Array.isArray(studyWeeks) && studyWeeks.length > 0;
  const checklistLocked = goal.kind === "learn_tech" && !checklistReady;
  const checklistLabel = studyJob.status === "failed" ? "清单生成失败" : "清单生成中";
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

  const sessions = sessionsOf(goal);
  const requested = searchParams.get("session");
  const sessionId = sessions.some((item) => item.id === requested) ? requested || undefined : sessions[0]?.id;

  return (
    <div className="flex w-full flex-col gap-3">
      {goal.kind === "learn_tech" ? (
        <div className="flex justify-end">
          <button
            type="button"
            disabled={checklistLocked}
            title={checklistLocked ? (studyJob.status === "failed" ? "清单没有生成出来" : "任务清单生成中") : undefined}
            className={
              checklistLocked
                ? "inline-flex h-8 cursor-default items-center rounded-md border border-[#E6E6E8] bg-[#F7F7F8] px-3 text-[13px] font-medium text-faint"
                : tactileClass
            }
            onClick={() => {
              if (!checklistLocked) setShowWeeks((v) => !v);
            }}
          >
            {checklistLocked ? checklistLabel : showWeeks ? "收起任务清单" : "任务清单"}
          </button>
        </div>
      ) : null}
      {message ? <p className="text-sm text-ink/80">{message}</p> : null}
      {goal.kind === "learn_tech" && showWeeks && checklistReady ? (
        <WeeklyPlan
          goal={goal}
          busy={busy}
          onReview={(week) => {
            setBusy(true);
            void api
              .studyReview(goal.id, true, "", week)
              .then((g) => {
                setGoal(g);
                const study = (g.life_config?.study || {}) as { weeks?: StudyWeek[] };
                const reviewed = (study.weeks || []).find((item) => item.index === week);
                const label = reviewed ? weekStateLabel(reviewed) : "完成";
                setMessage(
                  label === "提前完成" || label === "超时完成"
                    ? `已记为${label}，后面各周从今天起重新排开。`
                    : "本周已核对完成，后面各周从今天起重新排开。"
                );
              })
              .catch((e) => setMessage(String((e as Error).message || e)))
              .finally(() => setBusy(false));
          }}
        />
      ) : (
        <GoalChat
          goalId={goal.id}
          goalKind={goal.kind}
          goalTitle={displayTitle}
          questions={questions}
          lifeConfig={goal.life_config}
          sessionId={sessionId}
          goalStatus={goal.status}
          onRefresh={() => void reload()}
        />
      )}
    </div>
  );
}
