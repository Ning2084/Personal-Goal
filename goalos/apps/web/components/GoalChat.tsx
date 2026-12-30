"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Approval, type ChatMessage, type LifeResult } from "@/lib/api";
import { chatJob, runChatInBackground, subscribeChatJobs } from "@/lib/backgroundChat";
import { sessionsOf } from "@/lib/project";
import { useAuth } from "@/lib/auth";
import { Composer } from "@/components/Composer";
import { ResultBody } from "@/components/ResultBody";
import { kindLabel } from "@/lib/formatContent";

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

export function GoalChat({
  goalId,
  goalKind,
  goalTitle,
  questions = [],
  lifeConfig,
  sessionId,
  onRefresh,
}: {
  goalId: string;
  goalKind?: string;
  goalTitle?: string;
  questions?: string[];
  lifeConfig?: Record<string, unknown>;
  sessionId?: string;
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
  const [open, setOpen] = useState(false);
  const [wide, setWide] = useState(false);
  const [reading, setReading] = useState<LifeResult | null>(null);
  const [qIndex, setQIndex] = useState(0);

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
        return;
      }
      setBusy(false);
      if (job.status === "error") setError(job.error || "生成失败");
      void load();
    };
    apply();
    return subscribeChatJobs(apply);
  }, [goalId, sessionId, load]);

  const question = questions[qIndex] || null;
  const approval = pending[0];

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy || chatJob(goalId, sessionId)?.status === "running") return;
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
      if (question) {
        await api.answerGoal(goalId, { answers: { [question]: trimmed } });
        setQIndex((n) => n + 1);
      }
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

  async function interrupt() {
    setStopped(true);
    setBusy(false);
    try {
      await api.pauseGoal(goalId);
    } catch {
      /* 停下只保证这一轮不再往下展示 */
    }
  }

  async function decide(decision: "APPROVED" | "REJECTED") {
    if (!approval) return;
    const label = decision === "APPROVED" ? "允许一次" : "拒绝";
    setMessages((prev) => [
      ...prev,
      { id: `tmp_${Date.now()}`, goal_id: goalId, role: "user", content: label, created_at: new Date().toISOString() },
    ]);
    await api.decideApproval(approval.id, decision);
    setPending((prev) => prev.filter((a) => a.id !== approval.id));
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
  const plan = question ? `先确认：${question}` : "";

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
        <div className={`flex-1 space-y-4 overflow-y-auto px-4 py-2 ${reading ? "" : "chat-log"}`}>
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
              const text = m.role === "user" ? m.content : visibleText(m.content);
              if (!text) return null;
              return (
                <div key={m.id} className={m.role === "user" ? "flex justify-end" : ""}>
                  <div className={`max-w-[85%] text-sm leading-relaxed ${m.role === "user" ? "rounded-2xl bg-[#F3F3F4] px-4 py-2 text-ink" : "text-ink"}`}>
                    {text}
                  </div>
                </div>
              );
            })
          )}
          {busy && !reading && (
            <div className="text-sm text-[#5C5C5C]">
              {plan ? <p>{plan}</p> : null}
              <div className={plan ? "mt-2 flex items-center gap-3" : "flex items-center gap-3"}>
                <span className="inline-flex items-center gap-1">
                  思考
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ink" />
                </span>
                <button type="button" className="text-[#D4552B]" onClick={() => void interrupt()}>
                  停下
                </button>
              </div>
            </div>
          )}
          {stopped && <p className="text-sm text-[#5C5C5C]">已停下</p>}
        </div>
        {error && <p className="px-4 pb-1 text-xs text-amber">{error}</p>}
        <div className="p-3">
          <Composer value={input} onChange={setInput} onSubmit={(text) => void send(text)} disabled={busy} placeholder="输入消息，回车发送" />
        </div>
      </div>
      {open && (
        <aside className={`flex shrink-0 flex-col border-l border-[#E6E6E8] bg-[#FAFAFA] ${wide ? "w-[28rem]" : "w-72"}`}>
          <div className="flex items-center justify-end border-b border-[#E6E6E8] px-3 py-2">
            <button type="button" className="text-xs text-[#5C5C5C]" onClick={() => setWide((v) => !v)}>
              {wide ? "缩小" : "扩大"}
            </button>
          </div>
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
