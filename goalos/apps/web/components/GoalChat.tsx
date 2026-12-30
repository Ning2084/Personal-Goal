"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Approval, type ChatMessage, type LifeResult } from "@/lib/api";
import { chatJob, runChatInBackground, subscribeChatJobs } from "@/lib/backgroundChat";
import { sessionsOf } from "@/lib/project";
import { useAuth } from "@/lib/auth";
import { Composer } from "@/components/Composer";
import { ResultBody } from "@/components/ResultBody";
import { kindLabel } from "@/lib/formatContent";

function isPlaceholder(message: ChatMessage) {
  return message.role === "assistant" && ((message.content || "").trim() === "（模型未返回内容）" || message.metadata?.kind === "param_interrupt");
}

function visibleText(text: string) {
  return text
    .split("\n")
    .filter((line) => !/已处理|执行工具|正在执行/.test(line))
    .join("\n")
    .trim();
}

function fileName(title: string) {
  const base = title.trim() || "产出";
  if (/\.[a-z0-9]{1,8}$/i.test(base)) return base;
  return `${base}.md`;
}

function suggest(question: string, corpus: string) {
  const text = corpus || "";
  if (question.includes("周")) {
    const tagged = text.match(/(\d+)\s*周(?=\s*(?:做出|完成|计划|内|每周))/);
    const nums = [...text.matchAll(/(\d+)\s*周/g)]
      .filter((item) => !text.slice(Math.max(0, item.index! - 2), item.index).includes("第"))
      .map((item) => Number(item[1]))
      .filter((n) => n >= 2 && n <= 24);
    const picked = tagged?.[1] || (nums.length ? String(Math.max(...nums)) : "");
    if (picked) return { title: `${picked}周`, detail: `当前内容里写的是 ${picked} 周`, value: `${picked}周` };
    return { title: "8周", detail: "未写明时按 8 周安排", value: "8周" };
  }
  if (question.includes("人数")) {
    const found = text.match(/(\d+)\s*(?:人|位)/);
    if (found) return { title: `${found[1]}人`, detail: `当前内容里写的是 ${found[1]} 人`, value: `${found[1]}人` };
    return { title: "2人", detail: "未写明时按 2 人", value: "2人" };
  }
  const line = text.split("\n").map((part) => part.trim()).find((part) => part && !part.startsWith("请填写"));
  if (line) return { title: line.slice(0, 18), detail: "按当前内容里已经写明的说法", value: line.slice(0, 80) };
  return { title: "沿用当前内容", detail: "按已经写在对话里的说法", value: "按当前内容" };
}

function openClarify(rows: ChatMessage[]): string | null {
  for (let i = rows.length - 1; i >= 0; i -= 1) {
    const row = rows[i];
    if (row.role === "user") return null;
    if (row.role !== "assistant") continue;
    if (row.metadata?.kind === "produce_clarify") return row.content.trim() || null;
    return null;
  }
  return null;
}

export function GoalChat({
  goalId,
  goalKind,
  goalTitle,
  questions = [],
  lifeConfig,
  sessionId,
  goalStatus,
  reviewBusy,
  onReviewWeek,
  onRefresh,
}: {
  goalId: string;
  goalKind?: string;
  goalTitle?: string;
  questions?: string[];
  lifeConfig?: Record<string, unknown>;
  sessionId?: string;
  goalStatus?: string;
  reviewBusy?: boolean;
  onReviewWeek?: (week: number) => void;
  onRefresh?: () => void;
}) {
  const { user } = useAuth();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Approval[]>([]);
  const [results, setResults] = useState<LifeResult[]>([]);
  const [open, setOpen] = useState(goalKind === "learn_tech");
  const [wide, setWide] = useState(false);
  const [reading, setReading] = useState<LifeResult | null>(null);
  const [qIndex, setQIndex] = useState(0);
  const [approvalIndex, setApprovalIndex] = useState(0);
  const [other, setOther] = useState("");
  const [live, setLive] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const held = useRef(false);

  const load = useCallback(async () => {
    const [rows, files, approvals] = await Promise.all([
      api.listChat(goalId),
      api.listGoalResults(goalId).catch(() => [] as LifeResult[]),
      api.listApprovals().catch(() => [] as Approval[]),
    ]);
    setMessages(rows);
    setResults(files);
    setPending(approvals.filter((a) => a.goal_id === goalId && a.status === "PENDING"));
  }, [goalId]);

  useEffect(() => {
    void load().catch((e) => setError(String((e as Error).message || e)));
  }, [load]);

  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    const apply = () => {
      const job = chatJob(goalId, sessionId);
      if (!job) return;
      if (job.status === "running") {
        setBusy(true);
        setLive(job.partial || "");
        return;
      }
      setBusy(false);
      setLive("");
      if (job.status === "error") setError(job.error || "生成失败");
      void load();
    };
    apply();
    return subscribeChatJobs(apply);
  }, [goalId, sessionId, load]);

  const qCursor = questions.length ? Math.min(qIndex, questions.length - 1) : 0;
  const question = questions[qCursor] || null;
  const approvalAt = pending.length ? Math.min(approvalIndex, pending.length - 1) : 0;
  const approval = pending[approvalAt] || null;

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy || question || chatJob(goalId, sessionId)?.status === "running") return;
    setBusy(true);
    setStopped(false);
    setError(null);
    setInput("");
    setMessages((prev) => [
      ...prev,
      {
        id: `tmp_${Date.now()}`,
        goal_id: goalId,
        role: "user",
        content: trimmed,
        created_at: new Date().toISOString(),
        metadata: sessionId ? { session_id: sessionId } : {},
      },
    ]);
    try {
      await runChatInBackground(goalId, trimmed, sessionId);
      if (!mounted.current) return;
      await load();
      onRefresh?.();
    } catch (e) {
      setError(String((e as Error).message || e));
      await load().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function confirm(value: string) {
    const trimmed = value.trim();
    if (!trimmed || busy || chatJob(goalId, sessionId)?.status === "running") return;
    const original = [...messages].reverse().find((item) => item.role === "user")?.content || trimmed;
    setConfirmed(true);
    setBusy(true);
    setStopped(false);
    setError(null);
    setMessages((prev) => prev.filter((item) => !isPlaceholder(item)));
    try {
      await runChatInBackground(goalId, original, sessionId, trimmed, question || undefined);
      if (!mounted.current) return;
      await load();
      onRefresh?.();
    } catch (e) {
      setError(String((e as Error).message || e));
      await load().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function interrupt() {
    setStopped(true);
    setBusy(false);
    try {
      await api.pauseGoal(goalId);
    } catch {
      /* 停下只保证这一轮不再往下展示 */
    }
  }

  async function decide(decision: "APPROVED" | "REJECTED", target: Approval) {
    const label = decision === "APPROVED" ? "允许一次" : "拒绝";
    setMessages((prev) => [
      ...prev,
      { id: `tmp_${Date.now()}`, goal_id: goalId, role: "user", content: label, created_at: new Date().toISOString() },
    ]);
    await api.decideApproval(target.id, decision);
    setPending((prev) => prev.filter((a) => a.id !== target.id));
    setApprovalIndex(0);
    await load();
  }

  const FIELD: Record<string, string> = {
    topics: "主题",
    topic: "主题",
    cadence: "周期",
    region: "地域",
    language: "语言",
    hours: "每周时间",
    city: "城市",
    taste: "口味",
    genre: "题材",
  };
  const rows: { label: string; value: string }[] = [];
  if (user?.name) rows.push({ label: "名字", value: user.name });
  if (user?.email) rows.push({ label: "邮箱", value: user.email });
  const task = goalTitle || kindLabel(goalKind);
  if (task) rows.push({ label: "任务", value: task });
  for (const [key, value] of Object.entries(lifeConfig || {})) {
    const label = FIELD[key];
    if (!label || (typeof value !== "string" && typeof value !== "number")) continue;
    const text = String(value).trim();
    if (!text || text.length > 48) continue;
    rows.push({ label, value: text });
  }

  const firstSession = sessionsOf({ life_config: lifeConfig })[0]?.id || "";
  const shown = messages.filter((m) => {
    if (!sessionId) return true;
    const sid = String(m.metadata?.session_id || "");
    if (!sid) return sessionId === firstSession;
    return sid === sessionId;
  });
  const clarify = openClarify(shown);
  const infoPrompt = question || clarify || "";
  const showApproval = Boolean(approval);
  const showInfo = !showApproval && !confirmed && Boolean(infoPrompt);
  const corpus = [goalTitle, ...shown.map((item) => item.content)].filter(Boolean).join("\n");
  const suggested = infoPrompt ? suggest(infoPrompt, corpus) : null;

  useEffect(() => {
    setConfirmed(false);
  }, [questions.join("\n"), clarify]);

  useEffect(() => {
    if (!showInfo) {
      held.current = false;
      return;
    }
    if (held.current) return;
    if (goalStatus !== "ACTIVE" && goalStatus !== "RUNNING") return;
    held.current = true;
    void api.pauseGoal(goalId).then(() => onRefresh?.()).catch(() => undefined);
  }, [showInfo, goalStatus, goalId, onRefresh]);

  useEffect(() => {
    const el = logRef.current;
    if (!el || reading) return;
    el.scrollTop = el.scrollHeight;
  }, [live, messages.length, reading]);

  return (
    <div className="flex h-[calc(100vh-4.5rem)] min-h-[540px] overflow-hidden rounded-2xl border border-[#E6E6E8] bg-white">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-end px-3 py-2">
          <button
            type="button"
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[#5C5C5C] hover:bg-[#F3F3F4] hover:text-ink"
            aria-expanded={open}
            aria-label="侧栏"
            title="侧栏"
            onClick={() => setOpen((v) => !v)}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <rect x="2" y="2.5" width="12" height="11" rx="1.5" />
              <path d="M10 2.5v11" />
            </svg>
          </button>
        </div>
        <div ref={logRef} className={`flex-1 space-y-4 overflow-y-auto px-4 py-2 ${reading ? "" : "chat-log"}`}>
          {reading ? (
            <div>
              <button type="button" className="mb-3 text-sm text-ink" onClick={() => setReading(null)}>
                返回对话
              </button>
              <h2 className="mb-3 text-lg font-semibold text-ink">{fileName(reading.title)}</h2>
              <ResultBody body={reading.body || reading.summary} wide />
            </div>
          ) : (
            shown.map((m) => {
              if (isPlaceholder(m)) return null;
              const text = m.role === "user" ? m.content : visibleText(m.content);
              if (!text) return null;
              return (
                <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
                  <div
                    className={`max-w-[85%] whitespace-pre-wrap text-sm leading-relaxed text-ink ${
                      m.role === "user"
                        ? "rounded-2xl bg-[#F3F3F4] px-4 py-2"
                        : "rounded-2xl border border-[#E6E6E8] bg-[#FAFAFA] px-4 py-3"
                    }`}
                  >
                    {text}
                  </div>
                </div>
              );
            })
          )}
          {live && !reading && !showInfo ? (
            <div className="flex justify-start">
              <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl border border-[#E6E6E8] bg-[#FAFAFA] px-4 py-3 text-sm leading-relaxed text-ink">{live}</div>
            </div>
          ) : null}
          {busy && !live && !reading && !showInfo && <p className="text-sm text-[#5C5C5C]">...</p>}
          {stopped && <p className="text-sm text-[#5C5C5C]">已停下</p>}
        </div>
        {error && <p className="px-4 pb-1 text-xs text-amber">{error}</p>}
        <div className="p-3">
          {showApproval && approval ? (
            <AskCard
              prompt={(approval.risk_summary || approval.reason || "请确认是否允许").trim()}
              index={approvalAt}
              total={pending.length}
              onPrev={() => setApprovalIndex((n) => Math.max(0, n - 1))}
              onNext={() => setApprovalIndex((n) => Math.min(pending.length - 1, n + 1))}
              options={[
                {
                  title: "允许一次",
                  detail: (approval.action_summary || String(approval.arguments?.brief || "")).trim(),
                  recommended: true,
                  onPick: () => void decide("APPROVED", approval),
                },
                {
                  title: "拒绝",
                  detail: approval.reason && approval.reason !== (approval.risk_summary || "").trim() ? approval.reason : "",
                  onPick: () => void decide("REJECTED", approval),
                },
              ]}
            />
          ) : null}
          {showInfo && suggested ? (
            <AskCard
              prompt={infoPrompt}
              index={question ? qCursor : 0}
              total={question ? questions.length : 1}
              onPrev={() => setQIndex((n) => Math.max(0, n - 1))}
              onNext={() => setQIndex((n) => Math.min(questions.length - 1, n + 1))}
              options={[
                {
                  title: suggested.title,
                  detail: suggested.detail,
                  recommended: true,
                  onPick: () => void confirm(suggested.value),
                },
              ]}
              other={other}
              onOther={setOther}
              disabled={busy}
              onSubmitOther={() => {
                const text = other.trim();
                if (!text || busy) return;
                setOther("");
                void confirm(text);
              }}
              onIndifferent={() => {
                if (busy) return;
                setOther("");
                void confirm("无偏好");
              }}
            />
          ) : null}
          {!showApproval && !showInfo ? (
            <Composer
              value={input}
              onChange={setInput}
              onSubmit={(text) => void send(text)}
              disabled={busy}
              onStop={() => void interrupt()}
              placeholder="输入消息，回车发送"
            />
          ) : null}
        </div>
      </div>
      {open && (
        <aside className={`flex shrink-0 flex-col border-l border-[#E6E6E8] bg-[#FAFAFA] ${wide ? "w-[28rem]" : "w-80"}`}>
          <div className="flex items-center justify-end border-b border-[#E6E6E8] px-3 py-2">
            <button type="button" className="text-xs text-[#5C5C5C]" onClick={() => setWide((v) => !v)}>
              {wide ? "缩小" : "扩大"}
            </button>
          </div>
          {goalKind === "learn_tech" ? (
            <TaskList lifeConfig={lifeConfig} waiting={Boolean(question)} busy={reviewBusy} onReview={onReviewWeek} />
          ) : null}
          <div className="border-b border-[#E6E6E8] p-4">
            <div className="text-sm font-medium text-ink">用户画像</div>
            <dl className="mt-3">
              {rows.map((row) => (
                <div key={`${row.label}-${row.value}`} className="flex gap-3 py-1 text-sm">
                  <dt className="w-16 shrink-0 text-[#6E6E6E]">{row.label}</dt>
                  <dd className="min-w-0 break-all text-ink">{row.value}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="flex-1 overflow-y-auto p-3">
            <div className="px-1 pb-2 text-sm font-medium text-ink">产出</div>
            {results.map((file) => (
              <button
                key={file.id}
                type="button"
                className="block w-full truncate rounded-lg px-2 py-2 text-left text-sm text-ink hover:bg-white"
                onClick={() => {
                  setReading(file);
                  if (!file.is_read) void api.markInboxRead(file.id);
                }}
              >
                {fileName(file.title)}
              </button>
            ))}
          </div>
        </aside>
      )}
    </div>
  );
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

function TaskList({
  lifeConfig,
  waiting,
  busy,
  onReview,
}: {
  lifeConfig?: Record<string, unknown>;
  waiting: boolean;
  busy?: boolean;
  onReview?: (week: number) => void;
}) {
  const study = (lifeConfig?.study || {}) as { current_week?: number; weeks?: StudyWeek[] };
  const job = (lifeConfig?.study_job || {}) as { status?: string };
  const weeks = Array.isArray(study.weeks) ? study.weeks : [];
  const current = Number(study.current_week || 1);
  return (
    <div className="max-h-[46%] overflow-y-auto border-b border-[#E6E6E8] p-4">
      <div className="text-sm font-medium text-ink">任务清单</div>
      {!weeks.length ? (
        <p className="mt-2 text-sm leading-relaxed text-[#6E6E6E]">
          {waiting || job.status === "held"
            ? "确认周数之后才会生成，现在先停在这里。"
            : job.status === "failed"
              ? "清单没有生成出来。"
              : "任务清单还在生成。"}
        </p>
      ) : (
        <div className="mt-3 space-y-3">
          {weeks.map((week) => {
            const requirement = (week.requirements || []).find((item) => item.trim()) || week.acceptance || week.title || "";
            const label = weekStateLabel(week);
            const canReview = week.index === current && week.status !== "passed";
            return (
              <div key={week.index} className="rounded-xl border border-[#E6E6E8] bg-white px-3 py-3">
                <div className="text-sm font-medium text-ink">
                  第{week.index}周 {week.title}
                </div>
                <p className="mt-0.5 font-mono text-[11px] tabular-nums text-[#6E6E6E]">
                  {week.started_on || "—"} 至 {week.due_on || "—"}
                </p>
                {requirement ? <p className="mt-2 text-sm leading-relaxed text-ink/85">{requirement}</p> : null}
                <div className="mt-2 flex items-center gap-2">
                  {label ? <span className={`text-xs ${label === "未完成" ? "text-[#D4552B]" : "text-[#5C5C5C]"}`}>{label}</span> : null}
                  <button
                    type="button"
                    className="rounded-lg bg-[#F3F3F4] px-2.5 py-1 text-xs text-ink hover:bg-[#EAEAEB] disabled:opacity-40"
                    disabled={!canReview || busy || !onReview}
                    onClick={() => onReview?.(week.index)}
                  >
                    核对完成
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function AskCard({
  prompt,
  index,
  total,
  onPrev,
  onNext,
  options,
  other = "",
  onOther,
  onSubmitOther,
  onIndifferent,
  disabled,
}: {
  prompt: string;
  index: number;
  total: number;
  onPrev: () => void;
  onNext: () => void;
  options?: { title: string; detail: string; recommended?: boolean; onPick: () => void }[];
  other?: string;
  onOther?: (value: string) => void;
  onSubmitOther?: () => void;
  onIndifferent?: () => void;
  disabled?: boolean;
}) {
  return (
    <div className="rounded-2xl border border-[#E6E6E8] bg-white px-4 py-3.5 shadow-[0_8px_24px_rgba(0,0,0,0.06)]">
      <div className="flex items-start gap-3">
        <p className="min-w-0 flex-1 text-sm leading-relaxed text-ink">{prompt}</p>
        {total > 1 ? (
          <div className="flex shrink-0 items-center gap-1 pt-0.5 text-xs text-[#6E6E6E]">
            <button type="button" className="rounded p-0.5 hover:bg-[#F3F3F4] disabled:opacity-30" aria-label="上一条" disabled={index <= 0} onClick={onPrev}>
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                <path d="M10 3.5 5.5 8 10 12.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
            <span className="tabular-nums">
              {index + 1}/{total}
            </span>
            <button type="button" className="rounded p-0.5 hover:bg-[#F3F3F4] disabled:opacity-30" aria-label="下一条" disabled={index >= total - 1} onClick={onNext}>
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                <path d="M6 3.5 10.5 8 6 12.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          </div>
        ) : null}
      </div>
      {options && options.length > 0 ? (
        <div className="mt-2">
          {options.map((opt, i) => (
            <button
              key={opt.title}
              type="button"
              className="flex min-h-12 w-full items-center gap-3 rounded-xl px-1 py-3 text-left hover:bg-[#F7F7F8]"
              onClick={opt.onPick}
            >
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#E0E0E2] text-xs text-[#5C5C5C]">
                {i + 1}
              </span>
              <span className="shrink-0 text-sm font-medium text-ink">{opt.title}</span>
              {opt.recommended ? <span className="shrink-0 rounded-full bg-[#F3F3F4] px-2 py-0.5 text-xs text-[#5C5C5C]">推荐</span> : null}
              {opt.detail ? <span className="min-w-0 flex-1 truncate text-sm text-[#6E6E6E]">{opt.detail}</span> : null}
            </button>
          ))}
        </div>
      ) : null}
      {onSubmitOther ? (
        <form
          className="mt-1 flex min-h-12 items-center gap-3 rounded-xl px-1 py-3"
          onSubmit={(e) => {
            e.preventDefault();
            onSubmitOther();
          }}
        >
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#E0E0E2] text-xs text-[#5C5C5C]">
            {(options?.length || 0) + 1}
          </span>
          <span className="flex h-6 w-6 shrink-0 items-center justify-center text-[#6E6E6E]">
            <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <path d="M9.2 3.2 12.8 6.8 6 13.5H2.5V10L9.2 3.2Z" strokeLinejoin="round" />
            </svg>
          </span>
          <input
            value={other}
            disabled={disabled}
            writingsuggestions="false"
            placeholder="输入其他答案"
            className="plain-input h-10 w-56 max-w-[14rem] shrink-0 border-0 bg-transparent text-sm text-ink shadow-none outline-none ring-0 placeholder:text-[#8A8A8A] focus:border-0 focus:outline-none focus:ring-0 focus-visible:outline-none focus-visible:ring-0 disabled:opacity-50"
            onChange={(e) => onOther?.(e.target.value)}
          />
          <button
            type="button"
            disabled={disabled}
            className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg bg-[#F3F3F4] px-3 text-sm text-ink hover:bg-[#EAEAEB] disabled:opacity-50"
            onClick={onIndifferent}
          >
            无偏好
            <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
              <path d="M4 6.5 8 10.5 12 6.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </form>
      ) : null}
    </div>
  );
}
