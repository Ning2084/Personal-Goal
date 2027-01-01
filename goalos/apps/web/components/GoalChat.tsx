"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, notifyGoalsChanged, type Approval, type ChatMessage, type LifeResult } from "@/lib/api";
import { chatJob, runChatInBackground, stopChat, subscribeChatJobs, type ChatJob, type Step } from "@/lib/backgroundChat";
import { sessionsOf } from "@/lib/project";
import { Composer, markerView, splitMarkerLead, type QuickMarker } from "@/components/Composer";
import { CircleAlert } from "lucide-react";
import { ExecutionTrail } from "@/components/ExecutionTrail";
import { ChatMarkdown } from "@/components/ChatMarkdown";
import { ResultBody } from "@/components/ResultBody";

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

type InterruptOption = { title: string; detail?: string; value: string; recommended?: boolean };

function interruptCards(questions: string[], lifeConfig: Record<string, unknown> | undefined, corpus: string) {
  const stored = Array.isArray(lifeConfig?.interrupts) ? (lifeConfig?.interrupts as { question?: string; options?: InterruptOption[] }[]) : [];
  return questions.map((ask) => {
    const found = stored.find((item) => item?.question === ask);
    const options = (found?.options || []).filter((opt) => opt?.title && opt?.value);
    if (options.length) return { question: ask, options };
    const hinted = suggest(ask, corpus);
    return { question: ask, options: [{ title: hinted.title, detail: hinted.detail, value: hinted.value, recommended: true }] };
  });
}

const PREFERENCE_LABELS: Record<string, string> = {
  goal_text: "内容",
  title_phrase: "方向",
  topics: "关注领域",
  region: "地区",
  language: "语言",
  content_language: "语言",
  media_types: "影视类型",
  genres: "题材",
  reco_count: "推荐数量",
  avoid_genres: "不看",
  length_pref: "篇幅",
  origin: "出发",
  destination: "目的地",
  party_size: "人数",
  interests: "兴趣",
  pace: "节奏",
  location: "地点",
  meal_slot: "餐次",
  cuisine_prefs: "口味",
  avoid_cuisines: "不吃",
  budget_cny: "预算",
  week_count: "周数",
  cadence: "周期",
  exclude_keywords: "排除",
  transport_prefs: "交通",
  hotel_prefs: "住宿",
  hours: "每周时间",
  level: "当前基础",
  outcome: "验收目标",
  constraints: "限制条件",
  resources: "已有资源",
  platform: "平台偏好",
  author: "作者偏好",
  depart_at: "出发时间",
  return_at: "返程时间",
  sources: "信息来源",
  weekly_hours: "每周投入",
  goal_theme: "目标类型",
};

const PREFERENCE_ORDER = Object.keys(PREFERENCE_LABELS);

const CADENCE_LABELS: Record<string, string> = {
  weekly: "每周",
  biweekly: "每两周",
  monthly: "每月",
  bimonthly: "每两月",
  quarterly: "每季度",
  semiannual: "每半年",
  daily: "每天",
  on_demand: "按需",
  event: "按行程",
  weekday_lunch: "工作日午餐",
};

function preferenceText(key: string, value: unknown): string {
  if (value == null || value === true || value === false) return "";
  const raw = Array.isArray(value) ? value.map((item) => String(item).trim()).filter((item) => item && item !== "其他") : [String(value).trim()];
  const parts = raw.filter((item) => item && item !== "未确认" && item !== "（未设）");
  if (!parts.length) return "";
  if (key === "week_count") {
    const count = parts[0].replace(/周$/, "");
    return count ? `${count}周` : "";
  }
  if (key === "cadence") return parts.map((item) => CADENCE_LABELS[item] || item).join("、");
  if (key === "party_size") return parts[0].endsWith("人") ? parts[0] : `${parts[0]}人`;
  if (key === "budget_cny" && /^\d+$/.test(parts[0])) return `${parts[0]}元`;
  return parts.join("、");
}

function preferenceRows(lifeConfig: Record<string, unknown> | undefined, goalKind?: string, goalTitle?: string) {
  const prefs = (lifeConfig?.preferences || {}) as Record<string, unknown>;
  const seen = new Set<string>();
  const rows: { label: string; value: string }[] = [];
  for (const key of PREFERENCE_ORDER) {
    if (goalKind === "learn_tech" && (key === "cadence" || (key === "goal_text" && prefs.title_phrase))) continue;
    const label = PREFERENCE_LABELS[key];
    if (!label || seen.has(label)) continue;
    const text = preferenceText(key, prefs[key]);
    if (!text) continue;
    if (key === "title_phrase" && rows.some((row) => row.value.includes(text) || text.includes(row.value))) continue;
    seen.add(label);
    rows.push({ label, value: text.length > 80 ? `${text.slice(0, 80)}…` : text });
  }
  const titled = (goalTitle || "").trim();
  if (goalKind === "learn_tech" && titled && !rows.some((row) => row.label === "内容" || row.label === "方向")) {
    rows.unshift({ label: "内容", value: titled.length > 80 ? `${titled.slice(0, 80)}…` : titled });
  }
  return rows;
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
  criteria,
  background,
  deadline,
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
  criteria?: string[];
  background?: string | null;
  deadline?: string | null;
  questions?: string[];
  lifeConfig?: Record<string, unknown>;
  sessionId?: string;
  goalStatus?: string;
  reviewBusy?: boolean;
  onReviewWeek?: (week: number) => void;
  onRefresh?: () => void;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Approval[]>([]);
  const [results, setResults] = useState<LifeResult[]>([]);
  const doc = lifeConfig?.document as { title: string; body: string; version: number; updated_at: string } | undefined;
  const delivery = (lifeConfig?.delivery || {}) as { pending?: boolean; stage?: string; enabled?: boolean; channel?: string; ask?: string };
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (window.innerWidth >= 768 && !lifeConfig?.is_project) setOpen(true);
  }, [goalId, doc?.version]);
  const [wide, setWide] = useState(false);
  const [reading, setReading] = useState<LifeResult | null>(null);
  const [viewDoc, setViewDoc] = useState(false);
  const [approvalIndex, setApprovalIndex] = useState(0);
  const [other, setOther] = useState("");
  const [jobState, setJob] = useState<ChatJob>();
  const produce = lifeConfig?.produce_job as {status?:string; error?:string} | undefined;
  const storedError = lifeConfig?.execution_error as {trace_id: string} | undefined;
  const intake = (lifeConfig?.intake_steps || []) as Step[];
  const [live, setLive] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const held = useRef(false);

  const latestVersion = useRef(doc?.version);
  useEffect(() => {
    if (doc?.version && latestVersion.current !== doc.version) {
      latestVersion.current = doc.version;
      void api.listGoalResults(goalId).then(setResults).catch(() => undefined);
    }
  }, [goalId, doc?.version]);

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

  const lastJob = useRef<ReturnType<typeof chatJob>>(undefined);
  useEffect(() => {
    const apply = () => {
      const job = chatJob(goalId, sessionId);
      if (!job || lastJob.current === job) return;
      lastJob.current = job;
      setJob(job);
      if (job.status === "running") {
        setBusy(true);
        setError(null);
        setLive(job.partial || "");
        return;
      }
      setBusy(false);
      setLive("");
      if (job.status === "done" && job.steps.some(s => s.name === "document.save")) notifyGoalsChanged();
      if (job.status === "error") {
        setConfirmed(false);
        setError(job.error || "生成失败");
      }
      if (job.status === "stopped") {
        setStopped(true);
        setConfirmed(false);
      }
      void load().catch(() => setError("无法刷新消息，请重新打开任务。"));
      onRefresh?.();
    };
    apply();
    return subscribeChatJobs(apply);
  }, [goalId, sessionId, load]);

  const question = questions[0] || null;
  const approvalAt = pending.length ? Math.min(approvalIndex, pending.length - 1) : 0;
  const approval = pending[approvalAt] || null;

  async function send(text: string, marker: QuickMarker | null = null) {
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
        metadata: { ...(sessionId ? { session_id: sessionId } : {}), ...(marker ? { marker } : {}) },
      },
    ]);
    try {
      await runChatInBackground(goalId, trimmed, sessionId, undefined, undefined, marker);
    } catch (e) {
      setError(String((e as Error).message || e));
      await load().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function confirm(value: string, ask?: string, answers?: { question: string; value: string }[]) {
    const trimmed = value.trim();
    if ((!trimmed && !answers?.length) || busy || chatJob(goalId, sessionId)?.status === "running") return;
    const original = [...messages].reverse().find((item) => item.role === "user")?.content || trimmed;
    setConfirmed(true);
    setOther("");
    setBusy(true);
    setStopped(false);
    setError(null);
    setMessages((prev) => prev.filter((item) => !isPlaceholder(item)));
    try {
      await runChatInBackground(
        goalId,
        original,
        sessionId,
        answers?.length ? undefined : trimmed,
        answers?.length ? undefined : ask || question || undefined,
        null,
        answers,
      );

    } catch (e) {
      setError(String((e as Error).message || e));
      setOther(trimmed);
      setConfirmed(false);
      await onRefresh?.();
      await load().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  async function chooseDelivery(enabled: boolean, channel?: "inbox" | "email" | "both") {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.setDelivery(goalId, enabled, channel);
      await onRefresh?.();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function interrupt() {
    stopChat(goalId, sessionId);
  }

  async function decide(decision: "APPROVED" | "REJECTED", target: Approval) {
    const label = decision === "APPROVED" ? "允许一次" : "拒绝";
    setMessages((prev) => [
      ...prev,
      { id: `tmp_${Date.now()}`, goal_id: goalId, role: "user", content: label, created_at: new Date().toISOString() },
    ]);
    setBusy(true);
    setError(null);
    try {
      await api.decideApproval(target.id, decision);
      setPending((prev) => prev.filter((a) => a.id !== target.id));
      setApprovalIndex(0);
      await load();
    } catch (err) {
      setError((err as Error).message);
      await load().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  const rows = preferenceRows(lifeConfig, goalKind, goalTitle);
  if (background && !background.includes("User answers:")) rows.push({label: "目标背景", value: background});
  if (deadline) rows.push({label: "截止时间", value: deadline});
  const totalQuestions = Number(lifeConfig?.question_count || questions.length);
  const current = totalQuestions - questions.length + 1;
  const channels = { inbox: "当前项目收件箱", email: "用户邮箱", both: "两个都发送" } as const;
  const channel = delivery.channel as keyof typeof channels;
  const scheduleName = ({
    news_brief: "周期报道", media_reco: "影视推荐", novel_reco: "书单推送",
    learn_tech: "每日重点", trip_plan: "行程提醒", dining_reco: "用餐提醒",
  } as Record<string, string>)[goalKind || ""];
  const hasSchedule = Boolean(scheduleName && doc && delivery.ask);
  const deliveryPrompt = delivery.stage === "channel" ? "发送到哪里？" : delivery.ask || "是否启动" + scheduleName + "？";

  const firstSession = sessionsOf({ life_config: lifeConfig })[0]?.id || "";
  const shown = messages.filter((m) => {
    if (m.metadata?.kind === "delivery" || m.metadata?.kind === "param_interrupt") return false;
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
  const cards = showInfo ? interruptCards([infoPrompt], lifeConfig, corpus) : [];
  const suggested = cards[0]?.options[0] ? cards[0].options[0] : infoPrompt ? suggest(infoPrompt, corpus) : null;

  useEffect(() => {
    setConfirmed(false);
    setOther("");
  }, [goalId, questions.join("\n"), clarify]);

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
    if (!el || reading || viewDoc) return;
    el.scrollTop = el.scrollHeight;
  }, [live, messages.length, reading, viewDoc, jobState?.steps.length, error]);

  return (
    <div className="relative flex h-[calc(100dvh-4.5rem)] min-h-[540px] overflow-hidden rounded-2xl border border-[#E6E6E8] bg-white">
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
          {viewDoc && doc ? (
            <article className="mx-auto max-w-3xl pb-6">
              <div className="mb-4 flex items-center justify-between text-sm">
                <button type="button" onClick={() => setViewDoc(false)}>返回对话</button>
                <a className="underline" href={"data:text/markdown;charset=utf-8," + encodeURIComponent(doc.body)} download={fileName(doc.title)}>下载 Markdown</a>
              </div>
              <ResultBody body={doc.body} />
            </article>
          ) : reading ? (
            <div>
              <button type="button" className="mb-3 text-sm text-ink" onClick={() => setReading(null)}>
                返回对话
              </button>
              <h2 className="mb-3 text-lg font-semibold text-ink">{fileName(reading.title)}</h2>
              <ResultBody body={reading.body || reading.summary} />
            </div>
          ) : (
            shown.map((m) => {
              if (isPlaceholder(m)) return null;
              const marked = m.role === "user" ? splitMarkerLead(m.content) : null;
              const tag = marked?.label ? { label: marked.label, chip: marked.chip || "" } : markerView(String(m.metadata?.marker || ""));
              const text = marked ? marked.text : visibleText(m.content);
              if (!text) return null;
              return (
                <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
                  <div className={`flex flex-col gap-1 ${m.role === "user" ? "max-w-[85%] items-end" : "w-full max-w-3xl items-start"}`}>
                    {m.role === "assistant" && Array.isArray(m.metadata?.steps) &&
                      <ExecutionTrail steps={m.metadata.steps as Step[]} />}
                    {tag?.label && tag.chip ? (
                      <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs ${tag.chip}`}>{tag.label}</span>
                    ) : null}
                    {m.role === "user" ? (
                      <div className="whitespace-pre-wrap rounded-2xl bg-[#F3F3F4] px-4 py-2 text-sm leading-relaxed text-ink">{text}</div>
                    ) : (
                      <div className="w-full py-0.5">
                        <ChatMarkdown text={text} />
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}
          {!viewDoc && !reading && !showApproval && <>
            {showInfo && intake.length > 0 && <ExecutionTrail steps={intake}/>}
            {!showInfo && jobState && (jobState.status === "running" || jobState.status === "error") &&
              <ExecutionTrail steps={jobState.steps} running={jobState.status === "running"} failed={jobState.status === "error"}/>}
          </>}
          {live && !reading && !showInfo ? (
            <div className="flex w-full max-w-3xl justify-start">
              <div className="w-full py-0.5"><ChatMarkdown text={live} /></div>
            </div>
          ) : null}
          {stopped && <p className="text-sm text-[#5C5C5C]">已停下</p>}
        </div>
        {!busy && (error || storedError || produce?.status === "failed" || goalStatus === "FAILED" || goalStatus === "BLOCKED") &&
          <div role="alert" className="mx-3 mt-2 flex flex-wrap items-center gap-2 rounded-xl border border-[#efd9ca] bg-[#fff9f5] px-3 py-2 text-sm text-[#8a4429]">
            <CircleAlert size={15}/><span>{error || (produce?.status === "failed" ? "上次定期生成失败，请检查服务状态。" : "上次执行失败，已保留任务条件。")}</span>
            {(jobState?.status === "error" || storedError) && !infoPrompt && !deliveryPending(lifeConfig) &&
              <button type="button" className="ml-auto underline" onClick={() => void send(jobState?.input || "重新生成")}>重试</button>}
            {(jobState?.traceId || storedError?.trace_id) && <a className="text-xs underline"
              href={"/observe?trace=" + (jobState?.traceId || storedError?.trace_id)}>查看链路</a>}
          </div>}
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
              key={infoPrompt}
              prompt={(totalQuestions > 1 ? current + " / " + totalQuestions + "　" : "") + (cards[0]?.question || infoPrompt)}
              index={0}
              total={1}
              onPrev={() => undefined}
              onNext={() => undefined}
              options={(cards[0]?.options || [suggested]).map((opt) => ({
                title: opt.title,
                detail: opt.detail || "",
                recommended: Boolean(opt.recommended),
                onPick: () => void confirm(opt.value, cards[0]?.question || infoPrompt),
              }))}
              other={other}
              onOther={setOther}
              disabled={busy}
              onSubmitOther={() => {
                const text = other.trim();
                if (!text || busy) return;
                setOther("");
                void confirm(text, infoPrompt);
              }}
            />
          ) : null}
          {deliveryPending(lifeConfig) && !showApproval && !showInfo ? (
            <AskCard
              prompt={deliveryPrompt}
              index={0} total={1} disabled={busy}
              onPrev={() => undefined} onNext={() => undefined}
              options={delivery.stage === "channel" ?
                (Object.keys(channels) as Array<keyof typeof channels>).map(key => ({
                  title: channels[key],
                  detail: "",
                  onPick: () => void chooseDelivery(true, key)
                })) : [
                  {title: "启动", detail: "", onPick: () => void chooseDelivery(true)},
                  {title: "不启动", detail: "", onPick: () => void chooseDelivery(false)},
                ]}
            />
          ) : null}
          {!showApproval && !showInfo && !deliveryPending(lifeConfig) ? (
            <Composer
              value={input}
              onChange={setInput}
              onSubmit={(text, marker) => void send(text, marker)}
              disabled={busy}
              onStop={() => void interrupt()}
              placeholder="输入消息，回车发送"
            />
          ) : null}
        </div>
      </div>
      {open && (
        <aside aria-label="任务侧栏" className={`flex max-w-full shrink-0 flex-col overflow-y-auto border-l border-[#E6E6E8] bg-[#FAFAFA] max-md:absolute max-md:inset-y-0 max-md:right-0 max-md:z-10 max-md:shadow-xl ${wide ? "w-[min(28rem,45%)] max-md:w-full" : "w-[min(19rem,31%)] max-md:w-80"}`}>
          <div className="flex items-center justify-end border-b border-[#E6E6E8] px-3 py-2">
            <button type="button" className="mr-auto text-xs text-[#5C5C5C]" onClick={() => setOpen(false)}>收起侧栏</button>
            <button type="button" className="hidden text-xs text-[#5C5C5C] md:block" onClick={() => setWide((v) => !v)}>
              {wide ? "缩小" : "扩大"}
            </button>
          </div>
          <section className="border-b border-[#E6E6E8] px-4 py-5">
            <h2 className="text-sm font-semibold text-ink">用户画像</h2>
            {rows.length > 0 && <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2.5 text-sm leading-6">
              {rows.map(row => <div className="contents" key={row.label}>
                <dt className="text-[#686868]">{row.label}</dt>
                <dd className="min-w-0 break-words text-ink">{row.value}</dd>
              </div>)}
            </dl>}
          </section>
          <section className="border-b border-[#E6E6E8] px-4 py-5">
            <h2 className={`flex justify-between text-sm font-semibold text-ink ${doc || results.length ? "mb-3" : ""}`}>产出
              {doc ? <span className="text-xs font-normal text-[#1F7A4D]">v{doc.version}</span> : null}
            </h2>
            {doc ? <button type="button" className="block w-full rounded-xl border border-[#E6E6E8] bg-white px-3 py-3 text-left text-sm hover:border-[#1F7A4D]"
              onClick={() => { setReading(null); setViewDoc(true); if (window.innerWidth < 768) setOpen(false); }}>
              <span className="block break-words font-medium">{fileName(doc.title)}</span>
              <time className="mt-1.5 block text-xs tabular-nums text-[#666]">{new Date(doc.updated_at).toLocaleString()}</time>
            </button> : null}
            {results.map((file) => (
              <button
                key={file.id}
                type="button"
                className="block w-full truncate rounded-lg px-2 py-2 text-left text-sm text-ink hover:bg-white"
                onClick={() => {
                  setViewDoc(false);
                  if (window.innerWidth < 768) setOpen(false);
                  setReading(file);
                  if (!file.is_read) void api.markInboxRead(file.id);
                }}
              >
                {fileName(file.title)}
              </button>
            ))}
          </section>
          {hasSchedule && <section className="border-b border-[#E6E6E8] px-4 py-5">
            <h2 className="text-sm font-semibold text-ink">{scheduleName}</h2>
            <div className="mt-3 flex gap-1 rounded-lg bg-[#ECECEE] p-1 text-sm" role="group" aria-label={scheduleName}>
              {[true, false].map(enabled => {
                const selected = delivery.enabled === enabled;
                return <button key={String(enabled)} type="button" aria-pressed={selected} disabled={busy || selected}
                  className={`flex-1 rounded-md py-1.5 transition-colors ${selected ? "bg-white font-medium text-ink shadow-sm" : "text-[#666] hover:text-ink"}`}
                  onClick={() => void chooseDelivery(enabled)}>{enabled ? "启动" : "不启动"}</button>;
              })}
            </div>
            {delivery.enabled && <button className="mt-3 flex w-full justify-between text-xs text-[#555]" type="button"
              disabled={busy} onClick={() => void chooseDelivery(true)}><span>{channels[channel]}</span><span>更改渠道</span></button>}
          </section>}
          {goalKind === "learn_tech" && doc && (
            <TaskList lifeConfig={lifeConfig} waiting={Boolean(question)} busy={reviewBusy} onReview={onReviewWeek} />
          )}
          {!!criteria?.length && doc && (
            <details className="border-t border-[#E6E6E8] p-4 text-sm">
              <summary className="cursor-pointer font-medium">验收标准</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-[#555]">{criteria.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </details>
          )}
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

function deliveryPending(lifeConfig?: Record<string, unknown>) {
  const delivery = (lifeConfig?.delivery || {}) as { pending?: boolean; enabled?: boolean | null };
  return Boolean(delivery.pending) && delivery.enabled == null;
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
    <div className="max-h-[38vh] shrink-0 overflow-y-auto border-b border-[#E6E6E8] p-4">
      <div className="text-sm font-medium text-ink">任务清单</div>
      {!weeks.length ? (
        <p className="mt-2 text-sm leading-relaxed text-[#6E6E6E]">
          {waiting || job.status === "held"
            ? "确认下面这几项之后才会生成，现在先停在这里。"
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
              disabled={disabled}
              onClick={opt.onPick}
            >
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#E0E0E2] text-xs text-[#5C5C5C]">
                {i + 1}
              </span>
              <span className="min-w-0 break-words text-sm font-medium text-ink">{opt.title}</span>
              {opt.recommended ? <span className="shrink-0 rounded-full bg-[#E9F5EE] px-2 py-0.5 text-xs text-[#1F7A4D]">推荐</span> : null}
              {opt.detail ? <span className="min-w-0 flex-1 truncate text-sm text-[#6E6E6E]">{opt.detail}</span> : null}
            </button>
          ))}
        </div>
      ) : null}
      {onSubmitOther ? (
        <form
          className="mt-1 flex min-h-12 items-center gap-3 rounded-xl px-1 py-3 focus-within:ring-1 focus-within:ring-[#1F7A4D]"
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
            aria-label="其他，自定义答案"
            placeholder="输入其他答案"
            className="plain-input h-10 min-w-0 flex-1 border-0 bg-transparent text-sm text-ink shadow-none outline-none ring-0 placeholder:text-[#8A8A8A] focus:border-0 focus:outline-none focus:ring-0 focus-visible:outline-none focus-visible:ring-0 disabled:opacity-50"
            onChange={(e) => onOther?.(e.target.value)}
          />
          <button
            type="submit"
            disabled={disabled || !other.trim()}
            className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg bg-[#F3F3F4] px-3 text-sm text-ink hover:bg-[#EAEAEB] disabled:opacity-50"
          >
            确认
          </button>
        </form>
      ) : null}
    </div>
  );
}
