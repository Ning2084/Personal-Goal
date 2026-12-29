"use client";

import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api, type Approval, type ChatMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { kindLabel } from "@/lib/formatContent";

export function GoalChat({
  goalId,
  goalKind,
}: {
  goalId: string;
  goalKind?: string;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Approval[]>([]);
  const [deciding, setDeciding] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const { user } = useAuth();
  const kindZh = kindLabel(goalKind);
  const cacheKey = user?.id ? `goalos_chat:${user.id}:${goalId}` : null;

  const remember = useCallback(
    (rows: ChatMessage[]) => {
      if (!cacheKey || typeof window === "undefined") return;
      localStorage.setItem(cacheKey, JSON.stringify(rows));
    },
    [cacheKey]
  );

  const refreshPending = useCallback(async () => {
    const rows = await api.listApprovals();
    setPending(rows.filter((a) => a.goal_id === goalId && a.arguments?.approval_source === "chat"));
  }, [goalId]);

  const load = useCallback(async () => {
    try {
      const rows = await api.listChat(goalId);
      setMessages(rows);
      remember(rows);
      setError(null);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setLoading(false);
    }
  }, [goalId, remember]);

  useEffect(() => {
    if (cacheKey) {
      try {
        const raw = localStorage.getItem(cacheKey);
        if (raw) {
          const cached = JSON.parse(raw) as ChatMessage[];
          if (Array.isArray(cached) && cached.length) setMessages(cached);
        }
      } catch {
        /* 缓存坏了就等服务器 */
      }
    }
    setLoading(true);
    void load();
  }, [load, cacheKey]);

  useEffect(() => {
    let stop = false;
    const pull = () => {
      refreshPending().catch(() => {
        if (!stop) setPending([]);
      });
    };
    pull();
    const t = setInterval(pull, 8000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [refreshPending]);

  useEffect(() => {
    const onVis = () => {
      if (document.visibilityState === "visible") {
        void load();
        void refreshPending();
      }
    };
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("focus", onVis);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("focus", onVis);
    };
  }, [load, refreshPending]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, pending.length]);

  async function decide(approval: Approval, decision: "APPROVED" | "REJECTED") {
    setDeciding(approval.id);
    setError(null);
    try {
      await api.decideApproval(approval.id, decision);
      setPending((prev) => prev.filter((a) => a.id !== approval.id));
      await load();
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setDeciding(null);
    }
  }

  async function send(raw?: string) {
    const text = (raw ?? composerRef.current?.value ?? input).trim();
    if (!text || busy) return;
    setBusy(true);
    setError(null);
    setInput("");
    setMessages((prev) => [
      ...prev,
      {
        id: `tmp_${Date.now()}`,
        goal_id: goalId,
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      },
    ]);
    try {
      await api.postChat(goalId, text);
      await Promise.all([load(), refreshPending()]);
    } catch (e) {
      setError(String((e as Error).message || e));
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function clearHistory() {
    if (!messages.length || busy) return;
    if (!confirm("清空本任务的全部历史对话？此操作不可恢复。")) return;
    setBusy(true);
    setError(null);
    try {
      await api.clearChat(goalId);
      setMessages([]);
      if (cacheKey) localStorage.removeItem(cacheKey);
    } catch (e) {
      setError(String((e as Error).message || e));
      await load();
    } finally {
      setBusy(false);
    }
  }

  function onComposerKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    const composing = e.nativeEvent.isComposing || e.keyCode === 229;
    if (composing || e.key !== "Enter" || e.repeat) return;
    if (e.shiftKey) {
      e.preventDefault();
      const el = e.currentTarget;
      const value = el.value;
      const start = el.selectionStart ?? value.length;
      const end = el.selectionEnd ?? value.length;
      const next = `${value.slice(0, start)}\n${value.slice(end)}`;
      const caret = start + 1;
      setInput(next);
      requestAnimationFrame(() => {
        const node = composerRef.current;
        if (!node) return;
        node.focus();
        node.setSelectionRange(caret, caret);
      });
      return;
    }
    e.preventDefault();
    void send(e.currentTarget.value);
  }

  const placeholder =
    goalKind === "news_brief"
      ? "例如：下周多关注粮食安全；少写房价相关"
      : "例如：调整偏好、追问进度，或细化下一步想怎么做";

  return (
    <div className="flex h-[calc(100vh-210px)] min-h-[540px] flex-col overflow-hidden rounded-xl border border-[#E2DDD2] bg-[#FAF8F3] shadow-[0_1px_0_rgba(28,25,23,0.06)]">
      <div className="flex items-center justify-between gap-2 border-b border-line bg-[#FCFBF8] px-4 py-2.5">
        <div>
          <div className="text-sm font-medium text-ink">与任务对话</div>
          <div className="text-[11px] text-faint">保存在服务器。退出后再进入，这些记录仍在。</div>
        </div>
        <Button
          size="sm"
          variant="outline"
          className="h-8 border-[#DDD8CC] bg-[#FCFBF8] px-3 text-[13px] text-[#3D3A34] shadow-[0_1px_0_rgba(28,25,23,0.06)] hover:border-[#C4BDB0] hover:bg-white"
          disabled={busy || loading || !messages.length}
          onClick={() => void clearHistory()}
        >
          清空对话
        </Button>
      </div>
      <div className="flex flex-1 flex-col gap-3 overflow-y-auto px-4 py-3 text-sm">
        {loading && <p className="text-muted">正在加载以往对话…</p>}
        {!loading && !messages.length && (
          <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
            <svg width="28" height="28" viewBox="0 0 28 28" fill="none" className="text-muted" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <path d="M6 7.5h16v10H11l-5 3.5V7.5Z" strokeLinejoin="round" />
            </svg>
            <p className="mt-3 text-sm text-muted">还没有对话</p>
            <p className="mt-1 max-w-md text-balance text-center text-[13px] leading-relaxed text-faint">
              可以说说你更关心什么、想怎么改本期重点，助手会结合{kindZh || "本任务"}一起回复。
            </p>
          </div>
        )}
        {messages.map((m) => (
          <div
            key={m.id}
            className={`max-w-[90%] rounded-md px-3 py-2 ${
              m.role === "user" ? "ml-auto bg-moss text-white" : "bg-paper text-ink"
            }`}
          >
            <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>
            {m.created_at && (
              <div className={`mt-1 font-mono text-[10px] tabular-nums ${m.role === "user" ? "text-white/70" : "text-faint"}`}>
                {new Date(m.created_at).toLocaleString()}
              </div>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
      {pending.map((a) => (
        <div key={a.id} className="mx-3 mb-2 rounded-md border border-[#E7C8C4] bg-[#F8E8E6] px-3 py-3">
          <div className="text-xs font-medium tracking-wide text-amber">需要你确认</div>
          <p className="mt-1 text-sm leading-6 text-ink/90">
            {a.tool_name === "life.produce"
              ? `按对话写入收件箱，不使用任务里保存的设定。${String(a.arguments?.brief || "")}`
              : a.action_summary || a.risk_summary || a.reason}
          </p>
          <div className="mt-3 flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={deciding === a.id}
              onClick={() => void decide(a, "REJECTED")}
            >
              拒绝
            </Button>
            <Button size="sm" disabled={deciding === a.id} onClick={() => void decide(a, "APPROVED")}>
              {deciding === a.id ? "处理中…" : "允许"}
            </Button>
          </div>
        </div>
      ))}
      {error && <div className="px-4 text-xs text-amber">{error}</div>}
      <div className="border-t border-line bg-[#FCFBF8] p-3">
        <div className="flex items-end gap-2 rounded-md border border-line bg-white px-2 py-1.5 transition focus-within:border-[#1F4E3D] focus-within:ring-2 focus-within:ring-[#1F4E3D]/[0.12]">
          <textarea
            ref={composerRef}
            className="min-h-11 max-h-36 flex-1 resize-none bg-transparent px-1.5 py-2 text-sm text-ink outline-none placeholder:text-faint"
            placeholder={placeholder}
            value={input}
            rows={1}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onComposerKeyDown}
            disabled={busy}
          />
          <Button type="button" className="mb-0.5 h-9 shrink-0 gap-1 disabled:bg-[#8AA898] disabled:opacity-100" disabled={busy || !input.trim()} onClick={() => void send()}>
            {busy ? "…" : "发送"}
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <path d="M3 8h10M9.5 4.5 13 8l-3.5 3.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </Button>
        </div>
      </div>
    </div>
  );
}
