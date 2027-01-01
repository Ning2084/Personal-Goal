"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ApiError, api, type Goal } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { GoalChat } from "@/components/GoalChat";
import { kindLabel, longGoalTitle } from "@/lib/formatContent";
import { sessionsOf } from "@/lib/project";

/** 与后端 PRODUCE_JOB_STALE_SECONDS 对齐：超时 running 不当作仍在生成 */
const PRODUCE_STALE_MS = 30 * 60 * 1000;

function isProduceJobRunning(job?: { status?: string; started_at?: string } | null): boolean {
  if (job?.status !== "running") return false;
  if (!job.started_at) return true;
  const t = Date.parse(job.started_at);
  if (Number.isNaN(t)) return true;
  return Date.now() - t <= PRODUCE_STALE_MS;
}

export default function GoalDetailPage() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);

  const reload = async () => {
    if (!params.id) return;
    try {
      const g = await api.getGoal(params.id);
      setGoal(g);
      setLoadError("");
    } catch (err) {
      setLoadError((err as Error).message || "无法加载任务，请检查连接。");
    }
  };

  useEffect(() => {
    void reload();
    const t = setInterval(() => { if (!document.hidden) void reload(); }, 15000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.id]);

  const retry = loadError && <div role="alert" className="flex items-center gap-3 text-sm text-ink/80">
    <span>{loadError}</span>
    <button className="shrink-0 underline" onClick={() => void reload()}>重新加载</button>
  </div>;
  if (!goal || goal.id !== params.id) return <Card>{retry || "正在加载…"}</Card>;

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
      {retry}
      {message ? <p className="text-sm text-ink/80">{message}</p> : null}
      <GoalChat
        key={goal.id}
        goalId={goal.id}
        criteria={goal.acceptance_criteria}
        background={goal.background}
        deadline={goal.deadline}
        goalKind={goal.kind}
        goalTitle={displayTitle}
        questions={questions}
        lifeConfig={goal.life_config}
        sessionId={sessionId}
        goalStatus={goal.status}
        reviewBusy={busy}
        onReviewWeek={(week) => {
          setBusy(true);
          void api
            .studyReview(goal.id, true, "", week)
            .then((g) => {
              setGoal(g);
              const study = (g.life_config?.study || {}) as { weeks?: { index: number; outcome?: string }[] };
              const reviewed = (study.weeks || []).find((item) => item.index === week);
              const outcome = reviewed?.outcome;
              const label = outcome === "early" ? "提前完成" : outcome === "late" ? "超时完成" : outcome === "missed" ? "未完成" : "完成";
              setMessage(
                label === "提前完成" || label === "超时完成"
                  ? `已记为${label}，后面各周从今天起重新排开。`
                  : "本周已核对完成，后面各周从今天起重新排开。"
              );
            })
            .catch((e) => setMessage(String((e as Error).message || e)))
            .finally(() => setBusy(false));
        }}
        onRefresh={reload}
      />
    </div>
  );
}
